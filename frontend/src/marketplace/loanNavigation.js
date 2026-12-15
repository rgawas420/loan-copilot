import { calculatorPath } from "./calculators.js";

const link = (label, href) => ({ label, href });
const topic = (slug, label, description) => ({ ...link(label, `/marketplace/loans/${slug}`), description });
const group = (title, icon, items) => ({ title, icon, items });
const hidden = (item) => ({ ...item, hidden: true });   // page stays live, the menus skip it
const product = (slug, label) => link(label, `/marketplace/${slug}`);
const amounts = (name, calculator, values) => values.map((lakhs) =>
  link(`₹${lakhs >= 100 ? `${lakhs / 100} crore` : `${lakhs} lakh`} ${name}`, `${calculatorPath(calculator)}?amount=${lakhs * 100000}`));

export const loanNavigation = {
  "personal-loan": [
    [
      group("Overview", "▤", [
        product("personal-loan", "Personal Loan"),
        topic("pre-approved-personal-loan", "Pre-Approved Personal Loan", "Your lender may show an offer based on information it already has. Confirm the final terms and verification requirements before accepting."),
        link("Personal Loan Interest Rates", "/marketplace/personal-loan#pl-rates"),
        topic("personal-loan-app", "Personal Loan App", "Check who provides the loan, which permissions the app requests, and where you can review fees and repayment details."),
        topic("personal-loan-low-credit-score", "Personal Loan for Low Credit Score", "Review your credit report and assess affordability before making multiple applications."),
        topic("personal-loan-balance-transfer", "Personal Loan Balance Transfer", "Compare savings over the same remaining term after including closure and processing fees."),
        topic("loan-on-credit-card", "Loan on Credit Card", "Ask your card issuer whether the advance uses your credit limit and how repayment appears on your statement."),
      ]),
      group("By Need", "▱", [
        topic("medical-loan", "Medical Loan", "Check insurance coverage and payment deadlines before deciding what treatment costs need financing."),
        topic("travel-loan", "Travel Loan", "Include bookings, expenses and cancellation costs in your budget before borrowing for a trip."),
        topic("debt-consolidation-loan", "Debt Consolidation Loan", "List existing balances and compare the combined repayment cost with the proposed consolidation loan."),
        topic("wedding-loan", "Wedding Loan", "Set an event budget and estimate what you can repay after covering normal monthly expenses."),
        topic("personal-overdraft", "Personal Overdraft", "Check how interest is calculated on the balance used and whether a renewal fee applies."),
        topic("flexi-loan", "Flexi Loan", "Review drawdown limits, redraw conditions and whether monthly payments include principal."),
        topic("short-term-loan", "Short Term Loan", "Compare total fees and the higher monthly payments that can come with a shorter term."),
        topic("term-loan", "Term Loan", "Check the repayment schedule and whether instalments change with the interest rate."),
      ]),
    ],
    [group("By Amount", "₹", amounts("Personal Loan", "personal-loan-emi", [5, 10, 20, 30, 40, 50]))],
    [group("By Type", "▣", [
      topic("personal-loan-for-salaried", "Loan for Salaried Employees", "Prepare recent salary slips and bank statements showing salary deposits."),
      topic("personal-loan-for-self-employed", "Loan for Self Employed", "Ask whether the lender accepts tax returns and bank statements as proof of income."),
      topic("personal-loan-for-seniors", "Loan for Senior Citizens", "Check whether pension income qualifies and what age limits apply at repayment."),
      topic("personal-loan-for-nri", "Loan for NRI", "Check which lenders lend to NRIs, the Indian co-applicant they ask for and how you will repay from an NRE or NRO account."),
      // Off the menu but still live: these pages are indexed, so they keep their address and stay in the sitemap.
      hidden(topic("personal-loan-for-students", "Loan for Students", "Check income or co-applicant requirements and compare education-specific borrowing options.")),
      hidden(topic("personal-loan-for-doctors", "Loan for Doctors", "Ask whether professional registration and practice income can support your application.")),
      hidden(topic("personal-loan-for-women", "Loan for Women", "Check published eligibility and compare any fee or interest benefits against the total borrowing cost.")),
    ])],
  ],
  "business-loan": [
    [
      group("Overview", "▤", [
        product("business-loan", "Business Loan"),
        topic("business-loan-interest-rates", "Business Loan Interest Rates", "Compare annual rates, fees and repayment schedules for the same loan amount and term."),
        topic("business-loan-low-credit-score", "Business Loan for Low Credit Score", "Review business and owner credit records and gather evidence of business cash flow."),
        topic("msme-loan", "MSME Loan", "Check the lender’s MSME documentation requirements and whether it asks for Udyam registration."),
      ]),
      group("By Profession", "▣", [
        topic("business-loan-for-ca", "Loan for CA", "Check whether the lender considers professional credentials, client contracts or practice income."),
        topic("business-loan-for-doctors", "Loan for Doctors", "Separate equipment and operating costs when preparing a funding request for your practice."),
      ]),
    ],
    [group("By Schemes", "◎", [
      topic("dairy-farming-loan", "Dairy Farming Loan", "Prepare a budget covering livestock, feed, housing and veterinary expenses."),
      topic("small-business-loan", "Small Business Loan", "Estimate how much the business needs and test repayments against seasonal cash flow."),
      topic("goat-farming-loan", "Goat Farming Loan", "Include livestock, fencing, fodder and insurance in the project budget."),
      topic("startup-loan", "Startup Loan", "Prepare cash-flow projections and check how the lender assesses businesses with limited trading history."),
      topic("poultry-farm-loan", "Poultry Farm Loan", "Model housing, equipment and feed costs alongside projected production cycles."),
      topic("professional-loan", "Professional Loan", "Ask what proof of registration and professional income the lender requires."),
    ])],
    [group("By Need", "▱", [
      topic("mudra-loan", "Mudra Loan", "Confirm current scheme eligibility and permitted uses with a participating lender."),
      topic("pmegp-loan", "PMEGP Loan", "Check the current scheme criteria and project documentation with the administering agency."),
      topic("letter-of-credit", "Letter of Credit", "Agree on the required shipment and payment documents with your bank and trading partner."),
      topic("cgtmse-loan", "CGTMSE Loan", "Ask the lender whether the proposed credit facility qualifies for guarantee coverage."),
      topic("business-overdraft", "Business Overdraft", "Check the borrowing limit, usage-based interest and renewal requirements."),
      topic("working-capital-loan", "Working Capital Loan", "Use inventory, receivable and supplier payment cycles to estimate your funding gap."),
    ])],
  ],
  "home-loan": [
    [
      group("Overview", "▤", [
        product("home-loan", "Home Loan"),
        topic("home-loan-interest-rates", "Home Loan Interest Rates", "Compare the rate type, reset frequency and effect of rate changes on your instalments."),
        topic("home-loan-balance-transfer", "Home Loan Balance Transfer", "Subtract transfer and closure costs from projected interest savings."),
        topic("home-loan-low-credit-score", "Home Loan for Low Credit Score", "Review credit report errors and ask about the lender’s eligibility criteria before applying."),
        topic("home-loan-dsa", "Home Loan DSA", "Verify the agent’s affiliation and confirm the lender’s official terms before sharing documents."),
      ]),
      group("By Profession", "▣", [
        topic("home-loan-for-salaried", "Home Loan for Salaried Employees", "Gather salary proof and review how existing instalments affect your borrowing budget."),
        topic("home-loan-for-self-employed", "Home Loan for Self Employed", "Check the number of years of tax returns and financial statements the lender needs."),
        topic("home-loan-for-women", "Home Loan for Women", "Check whether ownership or co-ownership conditions apply to any advertised benefits."),
      ]),
    ],
    [group("By Amount", "₹", amounts("Home Loan", "home-loan-emi", [20, 30, 40, 60, 100, 200, 500]))],
    [group("By Schemes", "◎", [
      topic("home-renovation-loan", "Home Renovation Loan", "Prepare a contractor estimate and check which repairs the lender will finance."),
      topic("plot-loan", "Plot Loan", "Confirm what land types qualify and whether a construction deadline applies."),
      topic("top-up-home-loan", "Top-Up Home Loan", "Check existing loan history, property valuation and permitted uses for additional funds."),
      topic("home-construction-loan", "Home Construction Loan", "Ask how approved plans and construction milestones affect disbursement."),
      topic("nri-home-loan", "NRI Home Loan", "Check residency documentation, accepted income currencies and eligible repayment accounts."),
      topic("home-extension-loan", "Home Extension Loan", "Gather permits, design plans and a cost estimate for the additional space."),
    ])],
  ],
  "loan-against-property": [[group("Loan Types", "▤", [
    product("loan-against-property", "Loan Against Property"),
    topic("loan-against-car", "Loan Against Car", "Check vehicle ownership documents and how the lender values the vehicle."),
    topic("micro-loan", "Micro Loan", "Compare instalment frequency, loan costs and any group or guarantor requirements."),
    topic("two-wheeler-loan", "Two Wheeler Loan", "Compare the down payment, financed amount and total repayment for the vehicle."),
    topic("gold-loan", "Gold Loan", "Ask how the lender values eligible gold and what repayment or redemption terms apply."),
    topic("education-loan", "Education Loan", "Compare covered expenses, co-applicant requirements and interest during any study-period deferral."),
    topic("car-loan", "Car Loan", "Compare offers for the same vehicle price, down payment and repayment term."),
  ])], [group("Business & Project Loans", "▣", [
    topic("commercial-vehicle-loan", "Commercial Vehicle Loan", "Match the EMI to the income the truck, bus or tempo will earn, and check how the lender values the vehicle."),
    topic("construction-equipment-loan", "Construction Equipment Loan", "Check how much of the machine’s price is funded and whether the EMI fits the contracts you expect to win."),
    topic("construction-finance", "Construction Finance", "Prepare the approved plans, project costs and sales projections a lender reviews before funding a building project."),
    topic("lease-rental-discounting", "Lease Rental Discounting (LRD)", "Borrow against the rent a commercial property earns; the lease terms and tenant quality decide the amount."),
    topic("machinery-loan", "Machinery Loan", "Get a supplier quotation and check how much of the machine’s cost the lender funds and what security it takes."),
    topic("medical-equipment-loan", "Medical Equipment Loan", "Plan repayments for scanners, dental chairs or hospital equipment against the income they will add to your practice."),
    topic("project-finance", "Project Finance", "Prepare a detailed project report showing costs, your own contribution and the cash flow that will repay the loan."),
  ])]],
};

export const loanTopics = Object.entries(loanNavigation).flatMap(([category, columns]) =>
  columns.flatMap((groups) => groups.flatMap(({ items }) =>
    items.filter(({ description }) => description).map((item) => ({ ...item, category })))));

export function loanCategory(path) {
  return loanTopics.find(({ href }) => href === path)?.category;
}
