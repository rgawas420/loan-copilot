// The long guide under every calculator except Personal Loan Eligibility (which has its own, richer page).
// Plain JS only (seo.js reads the FAQs at build time). guideFor(calculator) returns one page object:
//   { title, definition, features, result, results, steps, method, example, table, extras, factors, tips, limits,
//     faq, articles, cta, related }
// Every table of figures is computed from the same functions the calculators use, so a page never disagrees with
// its calculator. Rates in the tables are examples, and each table says so.
import { annuityFactor, calculatorGroups, calculatorPath, estimateCardRewards, estimateFixedDeposit, estimateGst,
  estimateLoanEligibility, estimateMutualFund, estimateNps, estimatePrepayment, estimateRecurringDeposit,
  loanEligibilityAssumptions, projectInvestment } from "./calculators.js";

const { debtShare, maxAgeAtRepayment, propertyShare } = loanEligibilityAssumptions;
const rupeeFormat = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (value) => rupeeFormat.format(value);
const count = new Intl.NumberFormat("en-IN");
export const shortMoney = (value) => value >= 1e7 ? `₹${+(value / 1e7).toFixed(2)} crore` :
  value >= 1e5 ? `₹${+(value / 1e5).toFixed(1)} lakh` : money(value);
const tenureLabel = (months) => months % 12 ? `${months} months` : `${months / 12} year${months === 12 ? "" : "s"}`;
const emiOf = (amount, rate, months) => amount / annuityFactor(rate / 1200, months);

// "an EMI Calculator", "a Home Loan EMI Calculator"
export const withArticle = (name) => `${/^([AEIOU]|EMI|SIP|NPS)/.test(name) ? "an" : "a"} ${name}`;
// "home loan EMI calculator" for use inside a sentence
export const inSentence = (name) => name.toLowerCase().replace(/\b(emi|sip|nps|fd|gst)\b/g, (word) => word.toUpperCase());

const loanHelps = [
  ["⚖", "Compare sample offers", "See rates, fees and amounts side by side."],
  ["✓", "No credit check", "The calculators never touch your credit score."],
  ["☺", "Guided by Loan Copilot", "Know your chances and the documents to keep ready."],
  ["⌂", "Free calculators", "EMI, eligibility and prepayment tools."],
];
const planHelps = [
  ["✓", "Free and private", "No sign-up; nothing you enter is saved."],
  ["↗", "Compare scenarios", "Change one figure at a time and see the effect."],
  ["≡", "Clear assumptions", "Each page says how the figures are worked out."],
  ["⌂", "More calculators", "Deposits, SIP, NPS, GST and loan tools."],
];

// ---------------------------------------------------------------- EMI calculators

const loanPages = {
  "personal-loan": ["Personal Loan", "/marketplace/personal-loan"],
  "home-loan": ["Home Loan", "/marketplace/home-loan"],
  "business-loan": ["Business Loan", "/marketplace/business-loan"],
  "loan-against-property": ["Loan Against Property", "/marketplace/loan-against-property"],
  "gold-loan": ["Gold Loan", "/marketplace/loans/gold-loan"],
  "two-wheeler-loan": ["Two Wheeler Loan", "/marketplace/loans/two-wheeler-loan"],
  "car-loan": ["Car Loan", "/marketplace/loans/car-loan"],
  "education-loan": ["Education Loan", "/marketplace/loans/education-loan"],
  "mudra-loan": ["Mudra Loan", "/marketplace/loans/mudra-loan"],
  "term-loan": ["Business Loan", "/marketplace/business-loan"],
  "tractor-loan": ["Business Loan", "/marketplace/business-loan"],
};

// Example figures for each EMI table: rate (% a year), loan amounts and tenures in months.
const emiTables = {
  "emi-calculator": [10, [100000, 500000, 1000000, 2500000], [12, 36, 60]],
  "personal-loan": [10.5, [100000, 300000, 500000, 1000000], [12, 36, 60]],
  "home-loan": [8.5, [2000000, 3000000, 5000000, 7500000], [120, 240, 300]],
  "business-loan": [15, [500000, 1000000, 2000000, 5000000], [12, 36, 60]],
  "gold-loan": [10, [50000, 100000, 200000, 500000], [6, 12, 24]],
  "two-wheeler-loan": [12, [50000, 75000, 100000, 150000], [12, 24, 36]],
  "loan-against-property": [10, [2000000, 5000000, 7500000, 10000000], [60, 120, 180]],
  "term-loan": [12, [500000, 1000000, 2500000, 5000000], [36, 60, 84]],
  "tractor-loan": [12, [300000, 500000, 800000, 1000000], [24, 48, 60]],
  "mudra-loan": [11, [50000, 200000, 500000, 1000000], [12, 36, 60]],
  "car-loan": [9.5, [500000, 800000, 1000000, 1500000], [36, 60, 84]],
  "education-loan": [10, [500000, 1000000, 2000000, 4000000], [60, 84, 120]],
};

const emiNotes = {
  "emi-calculator": "Use the annual reducing-balance rate and enter the duration in months.",
  "personal-loan": "Compare the quoted EMI alongside processing fees and the total amount repayable.",
  "home-loan": "For a floating-rate loan, test a higher rate to see how the payment could change.",
  "business-loan": "Compare the monthly payment with cash flow in slower months as well as peak months.",
  "gold-loan": "This tool models monthly instalments. If your lender quotes a bullet repayment or interest-only plan, use its schedule for comparison.",
  "two-wheeler-loan": "Enter the amount financed after the down payment, including any charges added to the principal.",
  "loan-against-property": "Use the amount you plan to borrow, rather than the property’s market value.",
  "term-loan": "Use this model for monthly instalments and check the lender’s schedule if payments are quarterly or irregular.",
  "tractor-loan": "Some facilities use a seasonal schedule. Check whether the quoted repayment frequency is monthly before comparing.",
  "mudra-loan": "Use the loan amount, annual rate and tenure quoted by your lender. The tool does not select a scheme or assess eligibility.",
  "car-loan": "Enter the financed balance after any deposit or trade-in. Include insurance or fees only if they are financed.",
  "education-loan": "If interest is added during a study or grace period, use the balance at the start of repayment.",
};

function emiGuide(slug, name) {
  const loan = slug === "emi-calculator" ? "emi-calculator" : slug.replace(/-emi$/, "");
  const loanName = slug === "emi-calculator" ? "loan" : inSentence(name.replace(" EMI Calculator", ""));
  const [rate, amounts, tenures] = emiTables[loan];
  const example = emiOf(500000, 10, 36);
  const page = loanPages[loan];
  return {
    definition: `${withArticle(name).replace(/^a/, "A")} works out the fixed monthly instalment (EMI) that repays a ${loanName} over the tenure you choose, and how much of what you pay is interest.`,
    features: ["It shows the EMI, total interest and total amount payable as you type or move the sliders.",
      "It is free, needs no sign-up and does not check your credit score.",
      "It helps you choose an amount and tenure that fit your monthly budget before you apply.",
      "It lets you compare offers from different lenders on the same basis."],
    result: "Enter the loan amount, the annual interest rate and the tenure. The calculator shows:",
    results: ["Monthly EMI", "Total interest payable", "Total amount payable (principal plus interest)"],
    steps: ["Enter the loan amount you plan to borrow.", "Enter the annual interest rate quoted by the lender.",
      "Choose the tenure.", "Read the EMI and total interest, then change the tenure or amount to compare."],
    method: "EMI = P × r × (1 + r)ⁿ ÷ ((1 + r)ⁿ − 1), where P is the loan amount, r is the monthly rate (annual rate ÷ 12 ÷ 100) and n is the number of months. Interest is charged on the reducing balance, so early EMIs are mostly interest and later EMIs are mostly principal.",
    example: `A ₹5,00,000 loan at 10% a year for 36 months has an EMI of about ${money(example)} and total interest of about ${money(example * 36 - 500000)}.`,
    table: {
      title: `${name.replace(" Calculator", "")} for Common Loan Amounts`,
      intro: `Monthly EMI at an example rate of ${rate}% a year.`,
      head: ["Loan amount", ...tenures.map(tenureLabel)],
      rows: amounts.map((amount) => [shortMoney(amount), ...tenures.map((months) => money(emiOf(amount, rate, months)))]),
      note: "The rate is only an example. Use the rate your lender quotes.",
    },
    factors: [
      ["Loan amount", "A larger amount means a larger EMI for the same rate and tenure."],
      ["Interest rate", "A higher rate raises both the EMI and the total interest."],
      ["Tenure", "A longer tenure lowers the EMI but raises the total interest you pay."],
      ["Fixed or floating rate", "A floating rate can change during the loan, which changes the EMI or the tenure."],
      ["Fees added to the loan", "Charges added to the principal increase the amount you repay."],
    ],
    tips: {
      title: `How to Lower Your ${loanName === "loan" ? "Loan" : name.replace(" EMI Calculator", "")} EMI`,
      items: [
        ["Borrow less", "A larger down payment, or a smaller amount, lowers the EMI directly."],
        ["Choose a longer tenure", "The EMI falls, but the total interest rises. Check both figures."],
        ["Improve your credit score", "A good score can get you a lower rate."],
        ["Compare lenders", "Even a small difference in rate changes the EMI over a long tenure."],
        ["Prepay when you can", "Part-prepayment can lower the EMI or shorten the tenure."],
      ],
    },
    limits: emiNotes[loan],
    faq: [
      ["Does a longer tenure lower my EMI?", "Usually, for the same balance and interest rate. It can increase the interest paid over the life of the loan."],
      ["Why might the lender quote a different EMI?", "Fees added to principal, rounding, variable rates or different payment dates can change the schedule."],
      ["What is the formula for EMI?", "EMI = P × r × (1 + r)ⁿ ÷ ((1 + r)ⁿ − 1), where P is the loan amount, r the monthly interest rate and n the number of monthly instalments."],
      ["Is the EMI the same every month?", "On a fixed-rate loan, yes, apart from the last instalment. On a floating-rate loan, the EMI or the tenure can change when the rate changes."],
      ["Does part-prepayment reduce my EMI?", "It can. Lenders usually let you either lower the EMI or keep it and shorten the tenure. Ask which option your lender offers."],
      ["Does using the EMI calculator affect my credit score?", "No. The calculator does not request a credit report."],
    ],
    articles: ["how-emi-is-calculated", "fixed-vs-floating-interest-rate", "prepay-or-invest"],
    cta: page ? { title: `Find a ${inSentence(page[0])} for your needs`, points: ["Compare sample rates and fees", "Check the documents you need"],
      label: `Explore ${inSentence(page[0])}s`, href: page[1] } : null,
  };
}

// ---------------------------------------------------------------- Eligibility calculators

const eligibilityCommon = {
  improve: [
    ["Close small loans first", "Fewer existing EMIs leave more of your income for the new loan."],
    ["Add a co-applicant", "An earning co-applicant’s income can raise the amount."],
    ["Choose a longer tenure", "A lower EMI lets the same income support a larger loan, at more total interest."],
    ["Keep a good credit score", "Pay every bill on time and keep card use low."],
    ["Show all regular income", "Rent or other income you can prove may be counted by the lender."],
  ],
  rejection: [
    ["Low credit score", "Missed payments or high card use signal risk."],
    ["Too many existing EMIs", "Little income left after current EMIs."],
    ["Income that cannot be proved", "Cash income not shown in returns or bank statements."],
    ["Age at the end of the loan", "The loan would run past the lender’s age limit."],
    ["Mismatched details", "Details that do not match your documents."],
  ],
};

const eligibilityGuides = {
  "home-loan-eligibility": {
    loanName: "home loan", page: "home-loan", rate: 8.5, months: 240, age: 30,
    definition: "A home loan eligibility calculator estimates how much of your requested loan the chosen income, debts and repayment term can support.",
    result: "It shows an estimated loan amount, EMI, tenure, interest and total repayment.",
    steps: ["Enter your age, monthly take-home income and existing EMIs.", "Set the requested loan amount, annual rate and tenure.", "If you’ve selected a property, enter its value to include the property cap."],
    method: `This estimate allows ${debtShare * 100}% of take-home income for total EMIs and limits repayment to age ${maxAgeAtRepayment}. If you enter a property value, it also caps financing at ${propertyShare * 100}% of that value.`,
    example: () => `For a ₹30,00,000 request on a ₹40,00,000 property, ₹80,000 take-home pay and ₹10,000 in existing EMIs, the model estimates ${money(estimateLoanEligibility({ age: 30, desired: 3000000, income: 80000, existingEmi: 10000, annualRate: 8, tenure: 240, propertyValue: 4000000 }).principal)} at 8% over 20 years for an applicant aged 30.`,
    limits: "The result is an estimate. The lender can apply different income, credit, age or property rules during verification.",
    incomes: [25000, 40000, 50000, 75000, 100000, 150000, 200000],
    incomeWord: "Monthly take-home income",
    criteria: [["Age", "21 to 65 years at the end of the loan, by lender"], ["Income", "Regular salary or business income, with a lender-set minimum"],
      ["Work or business history", "Usually 2 years or more"], ["Credit score", "750 or more helps"], ["Property", "Clear title and approved plans"],
      ["Loan-to-value", "Up to 75% to 90% of the property value, by loan size (RBI limits)"]],
    documents: [["Identity and address proof", "PAN, Aadhaar"], ["Income proof", "Salary slips and Form 16, or ITRs and financial statements"],
      ["Bank statements", "Usually the last 6 months"], ["Property papers", "Sale agreement, title deeds, approved plan"]],
    faq: [
      ["Can I use it before choosing a property?", "Yes. Leave Property finalised set to No to estimate from income and repayment inputs alone."],
      ["Does viewing my result affect my credit score?", "The calculator does not request a credit report. A lender may do so during a formal application."],
    ],
    articles: ["home-loan-documents", "what-lenders-check", "fixed-vs-floating-interest-rate"],
  },
  "business-loan-eligibility": {
    loanName: "business loan", page: "business-loan", rate: 16, months: 48, age: 35,
    definition: "A business loan eligibility calculator estimates how much a lender could fund from your monthly business income, existing EMIs and chosen term.",
    result: "It shows an estimated loan amount, EMI, tenure, interest and total repayment.",
    steps: ["Enter your age, monthly business income and existing EMIs.", "Set the loan amount you need, the annual rate and the tenure.", "Compare how a longer tenure or a lower rate changes the amount."],
    method: `The estimate allows ${debtShare * 100}% of monthly business income for all EMIs, including the new loan, and ends the term by age ${maxAgeAtRepayment}.`,
    example: () => `With ₹1,20,000 of monthly business income and ₹15,000 in existing EMIs, a ₹15,00,000 request at 16% over 48 months is estimated at ${money(estimateLoanEligibility({ age: 35, desired: 1500000, income: 120000, existingEmi: 15000, annualRate: 16, tenure: 48 }).principal)}.`,
    limits: "Lenders assess income from ITRs, bank statements and GST returns, and also check business vintage, turnover and credit history.",
    incomes: [30000, 50000, 75000, 100000, 150000, 250000, 400000],
    incomeWord: "Monthly business income",
    criteria: [["Age", "Usually 21 to 65 years"], ["Business vintage", "Often 2 to 3 years or more"], ["Income", "Profit shown in ITRs and bank statements"],
      ["Turnover", "A lender-set minimum annual turnover"], ["Credit score", "Of the business and the owners; 700+ helps"], ["Registration", "GST, Udyam or other business registration"]],
    documents: [["KYC", "PAN and Aadhaar of owners; business PAN"], ["Business proof", "GST registration, Udyam or shop licence"],
      ["Income proof", "ITRs with financial statements, usually 2 to 3 years"], ["Bank statements", "Business account, usually 6 to 12 months"]],
    faq: [
      ["What income should I enter?", "Use the monthly income your business shows in its returns and bank statements after expenses, not sales or turnover."],
      ["Will a lender give exactly this amount?", "No. Treat it as a starting point; the lender decides after reviewing documents and your credit report."],
    ],
    articles: ["what-lenders-check", "secured-vs-unsecured-loans", "how-emi-is-calculated"],
  },
  "loan-against-property-eligibility": {
    loanName: "loan against property", page: "loan-against-property", rate: 10.5, months: 120, age: 40,
    definition: "A loan against property eligibility calculator estimates how much you can borrow against a property you own.",
    result: "It shows the smaller of what your income can repay and the property value limit, with the EMI, interest and total repayment.",
    steps: ["Enter the market value of the property.", "Enter your age, monthly income and existing EMIs.", "Set the loan amount, rate and tenure, and see which limit applies."],
    method: `The estimate allows ${debtShare * 100}% of monthly income for all EMIs and caps the loan at 60% of the property's market value.`,
    example: () => `For an ₹80,00,000 property, ₹1,50,000 monthly income and ₹20,000 existing EMIs, a ₹40,00,000 request at 10.5% over 10 years is estimated at ${money(estimateLoanEligibility({ age: 40, desired: 4000000, income: 150000, existingEmi: 20000, annualRate: 10.5, tenure: 120, propertyValue: 8000000, propertyShare: 0.6 }).principal)}.`,
    limits: "Lenders value the property themselves and set their own limit by property type, use and title. Residential, commercial and industrial properties are often treated differently.",
    incomes: [40000, 60000, 80000, 100000, 150000, 250000, 400000],
    incomeWord: "Monthly income",
    tableNote: "Before the property value limit, which also applies.",
    criteria: [["Age", "Usually 25 to 70 years at the end of the loan"], ["Property", "Self-owned residential, commercial or industrial, with clear title"],
      ["Loan-to-value", "Often 50% to 70% of the lender’s valuation"], ["Income", "Salary, business or rental income you can prove"],
      ["Credit score", "700 or more helps"]],
    documents: [["KYC", "PAN and Aadhaar of all owners"], ["Income proof", "Salary slips or ITRs with financial statements"],
      ["Bank statements", "Usually 6 to 12 months"], ["Property papers", "Title deeds, chain documents, tax receipts, approved plan"]],
    faq: [
      ["Which value does the lender use?", "The lender's own valuation, which can be lower than the price you expect. The loan limit is set on that value."],
      ["Can I use a property that is jointly owned?", "Usually all owners must join the loan as co-borrowers or guarantors. Ask the lender for its rule."],
    ],
    articles: ["secured-vs-unsecured-loans", "what-lenders-check", "how-emi-is-calculated"],
  },
};

function eligibilityGuide(slug, name) {
  const g = eligibilityGuides[slug];
  const loanTitle = name.replace(" Eligibility Calculator", "");
  const [, href] = loanPages[g.page];
  return {
    definition: g.definition,
    features: ["It estimates the amount you may be eligible for in a minute.",
      "It is free and does not request a credit report, so your score is not affected.",
      "It shows which limit applies: your income, your age or the property value.",
      "It helps you ask for an amount a lender is likely to approve."],
    result: g.result,
    results: ["Estimated eligible loan amount", "Estimated monthly EMI", "Tenure used and total interest"],
    steps: g.steps, method: g.method, example: g.example(), limits: g.limits,
    table: {
      title: `${loanTitle} Eligibility Based on Income`,
      intro: "The maximum amount for each monthly income, from this calculator’s model.",
      head: [g.incomeWord, "Maximum loan amount"],
      rows: g.incomes.map((income) => [money(income), shortMoney(estimateLoanEligibility({ age: g.age, desired: 1e12, income, existingEmi: 0, annualRate: g.rate, tenure: g.months }).principal)]),
      note: `Assumes no existing EMIs, ${g.rate}% a year over ${tenureLabel(g.months)}, age ${g.age}, and ${debtShare * 100}% of income for EMIs.${g.tableNote ? ` ${g.tableNote}` : ""} Lenders set their own limits.`,
    },
    extras: [
      { title: `${loanTitle} Eligibility Criteria`, intro: "The general criteria most lenders apply:", head: ["Criteria", "Requirement"], rows: g.criteria },
      { title: `Documents Required for a ${loanTitle}`, intro: "The calculator needs no documents. When you apply, lenders usually ask for:", head: ["Document", "Examples"], rows: g.documents },
    ],
    factors: [
      ["Income", "Higher, steady income supports a larger loan."],
      ["Existing EMIs", "Current EMIs reduce the room left for a new one."],
      ["Fixed obligations to income ratio (FOIR)", `The share of income going to all EMIs. This calculator allows ${debtShare * 100}%.`],
      ["Age", `The loan must end by the lender’s age limit; this calculator uses ${maxAgeAtRepayment}.`],
      ["Credit score", "A higher score improves approval chances and the rate."],
    ],
    tips: { title: `How to Improve ${loanTitle} Eligibility`, items: eligibilityCommon.improve },
    tips2: { title: `Common Reasons for ${loanTitle} Rejection`, items: eligibilityCommon.rejection },
    faq: [...g.faq,
      ["Is the eligibility calculator accurate?", "It is an estimate from the figures you enter and the assumptions shown. Lenders verify documents and apply their own rules."],
      ["How can I increase my eligibility?", "Close small loans, add an earning co-applicant, choose a longer tenure and keep a good credit score."],
      ["Does eligibility guarantee approval?", "No. Approval comes after the lender checks your documents, credit report and, where relevant, the property."],
    ],
    articles: g.articles,
    cta: { title: `Find a ${g.loanName} for your needs`, points: ["Compare sample rates and fees", "Check the documents you need"], label: `Explore ${g.loanName}s`, href },
  };
}

// ---------------------------------------------------------------- Prepayment calculators

function prepaymentGuide(slug, name) {
  const home = slug === "home-loan-prepayment";
  const [balance, rate, months, payments] = home ? [5000000, 8.5, 240, [100000, 250000, 500000, 1000000]] : [500000, 10, 36, [25000, 50000, 100000, 200000]];
  const example = estimatePrepayment({ balance, payment: payments[2], annualRate: rate, months });
  const loanName = home ? "home loan" : "personal loan";
  return {
    definition: "A prepayment calculator estimates the effect of making a one-time payment toward a loan’s outstanding principal.",
    features: ["It shows the interest you save with a part-prepayment.", "It compares a lower EMI with a shorter tenure.",
      "It is free and needs no sign-up.", "It helps you decide whether, and how much, to prepay."],
    result: "It compares keeping the term and lowering the EMI with keeping the EMI and shortening the term. It shows:",
    results: ["Revised EMI if you keep the tenure", "Revised tenure if you keep the EMI", "Interest saved in each case"],
    steps: ["Enter the outstanding principal and proposed prepayment.", "Enter the annual rate and the number of months remaining.", "Compare the interest savings, revised EMI and revised payoff time."],
    method: "The estimate subtracts the prepayment immediately. It recalculates EMI over the remaining term or models early payoff at the original EMI.",
    example: `With ${shortMoney(balance)} outstanding at ${rate}% and ${months} months left, a ${shortMoney(payments[2])} prepayment reduces the estimated EMI to ${money(example.reducedEmi)} if you keep the term. If you keep the EMI, the model estimates ${example.months} months remaining.`,
    table: {
      title: `Interest Saved by ${home ? "Home" : "Personal"} Loan Prepayment`,
      intro: `On ${shortMoney(balance)} outstanding at ${rate}% with ${months} months left (current EMI ${money(example.existingEmi)}).`,
      head: ["Prepayment", "Keep tenure: new EMI", "Keep tenure: interest saved", "Keep EMI: months left", "Keep EMI: interest saved"],
      rows: payments.map((payment) => {
        const result = estimatePrepayment({ balance, payment, annualRate: rate, months });
        return [shortMoney(payment), money(result.reducedEmi), money(result.emiInterestSaved), `${result.months}`, money(result.tenureInterestSaved)];
      }),
      note: "Assumes a fixed rate and that the prepayment is made today. Check any prepayment charge with your lender.",
    },
    factors: [
      ["Outstanding balance", "The larger the balance, the more interest a prepayment can save."],
      ["Interest rate", "The higher the rate, the more you save by prepaying."],
      ["Time left", "Prepaying early in the loan saves more, because early EMIs are mostly interest."],
      ["Option chosen", "Keeping the EMI and shortening the tenure usually saves the most interest."],
      ["Prepayment charges", home ? "For floating-rate home loans taken by individuals, lenders do not charge a prepayment penalty under RBI rules. Fixed-rate loans may carry a charge." : "Many personal loans charge a fee for part-prepayment or foreclosure, and some allow it only after a lock-in."],
    ],
    tips: {
      title: "When Prepaying Makes Sense",
      items: [
        ["Keep an emergency fund first", "Do not use money you may need in the next few months."],
        ["Compare with what the money could earn", "Prepaying a loan at a high rate is a guaranteed saving at that rate."],
        ["Prepay early in the loan", "The interest saved is highest in the first years."],
        ["Check the charges", "A fee can cancel out part of the saving."],
        ["Ask for a revised schedule", "Get the new EMI or tenure in writing from the lender."],
      ],
    },
    limits: "The model assumes a fixed rate and regular monthly payments. Compare estimated savings with any prepayment fee quoted by your lender.",
    faq: [
      ["Which option typically saves more interest?", "Keeping the EMI usually pays the balance down sooner. Lowering the EMI may be more helpful when you need monthly cash-flow relief."],
      ["Can I enter the full outstanding balance?", "Yes. The model then shows no further instalments. Ask the lender for the actual closure amount, including any accrued interest or fees."],
      [`Is there a charge for prepaying a ${loanName}?`, home ? "Lenders do not charge individuals a penalty for prepaying a floating-rate home loan. A fixed-rate loan may have a charge; check your loan agreement." : "Often, yes. Personal loans commonly charge a part-prepayment or foreclosure fee and may require a minimum number of EMIs first. Check your loan agreement."],
      ["How often can I prepay?", "It depends on the lender. Some allow any number of part-payments; others set a minimum amount or a limit per year."],
      ["Should I prepay or invest?", "Compare the loan’s interest rate with the after-tax return you expect, and keep an emergency fund. See the guide below."],
      ["Does prepayment affect my credit score?", "Prepaying does not harm your score. Closing a loan fully ends that account’s ongoing repayment record."],
    ],
    articles: ["prepay-or-invest", "how-emi-is-calculated", "fixed-vs-floating-interest-rate"],
    cta: { title: `Find a ${loanName} for your needs`, points: ["Compare sample rates and fees", "Check prepayment terms"], label: `Explore ${loanName}s`, href: home ? "/marketplace/home-loan" : "/marketplace/personal-loan" },
  };
}

// ---------------------------------------------------------------- Investment and other calculators

const investmentFaq = [
  ["Is the result guaranteed?", "No. The calculator uses the figures and assumptions you enter. Actual results depend on the provider and, for market-linked products, on markets."],
  ["Does the calculator store what I enter?", "No. The figures stay in your browser and are not saved."],
];

function depositGuide(postOffice) {
  const fd = (months, payout = "cumulative") => estimateFixedDeposit({ amount: 100000, annualRate: 7, months, payout });
  const base = postOffice ? {
    definition: "This calculator estimates interest and total receipts for a Post Office Time Deposit.",
    result: "It separates the principal returned at maturity from annual interest payouts.",
    steps: ["Enter the amount you plan to deposit.", "Choose a 1-, 2-, 3-, or 5-year term.", "Enter the annual rate published for that term."],
    method: "Interest compounds quarterly within each year and is paid out annually. The calculator assumes each payout is withdrawn.",
    example: "At an illustrative 8%, a ₹1,00,000 deposit produces roughly ₹8,243 in interest per year, before taxes.",
    limits: "The estimate assumes you hold for the full term and excludes taxes. Check the published rates and account rules before opening a deposit.",
    table: {
      title: "Post Office Time Deposit Returns by Term", intro: "For ₹1,00,000 at an example rate of 7% a year.",
      head: ["Term", "Interest each year", "Total interest", "Total received"],
      rows: [12, 24, 36, 60].map((months) => { const r = fd(months, "annual"); return [tenureLabel(months), money(r.regularPayout), money(r.interest), money(r.total)]; }),
      note: "India Post publishes a rate for each term every quarter. Use the current rate for your term.",
    },
    faq: [
      ["Is the example rate a current India Post rate?", "Use the published rate for your term. The rate in the example is illustrative."],
      ["Does the total include the original deposit?", "Yes. Total receipts combine the principal returned at maturity and the interest paid during the term."],
      ["Does the 5-year deposit give a tax benefit?", "The 5-year Post Office Time Deposit qualifies for a deduction under Section 80C in the old tax regime. Check the current rules."],
    ],
  } : {
    definition: "A fixed deposit calculator estimates the value of a lump sum at maturity.",
    result: "It separates your starting deposit from the interest earned.",
    steps: ["Enter the amount you plan to deposit.", "Choose the base annual rate and deposit tenure.", "Choose whether to receive interest at maturity, monthly, or quarterly and compare the estimates."],
    method: "For interest paid at maturity, the calculator compounds interest quarterly. For regular payouts, it estimates simple interest and assumes the interest is withdrawn rather than reinvested.",
    example: `₹1,00,000 deposited for one year at 8% becomes approximately ${money(100000 * 1.02 ** 4)} with quarterly compounding, before taxes.`,
    limits: "The estimate excludes taxes and early-withdrawal charges. Actual payout conventions and senior citizen rate differences vary by provider.",
    table: {
      title: "Fixed Deposit Maturity Value by Tenure", intro: "For ₹1,00,000 at an example rate of 7% a year, interest paid at maturity.",
      head: ["Tenure", "Interest earned", "Maturity value"],
      rows: [12, 24, 36, 60, 120].map((months) => { const r = fd(months); return [tenureLabel(months), money(r.interest), money(r.maturity)]; }),
      note: "Compounded quarterly, before tax. Rates differ by bank, tenure and age.",
    },
    faq: [
      ["Why might my bank show a different result?", "The product may use a different compounding or payout schedule, different rounding, or a different rate."],
      ["Is the interest shown after tax?", "No. The displayed maturity amount and interest are before tax."],
      ["Do senior citizens get a higher rate?", "Most banks offer senior citizens a higher rate. Enter the rate the bank quotes you."],
    ],
  };
  return {
    ...base,
    features: ["It shows the interest and the amount you receive.", "It compares payout options side by side.", "It is free and needs no sign-up.", "It helps you pick a tenure before you open a deposit."],
    results: ["Interest earned", "Maturity value or total received", "Regular payout, where chosen"],
    factors: [
      ["Deposit amount", "Interest grows in proportion to the amount."],
      ["Interest rate", "Rates differ by provider, tenure and, often, age."],
      ["Tenure", "A longer tenure earns more interest in total."],
      ["Compounding and payout", "Interest left to compound earns more than interest paid out."],
      ["Tax", "Interest is added to your income and taxed at your slab; TDS may be deducted above a threshold."],
    ],
    tips: { title: "Tips Before You Open a Deposit", items: [
      ["Compare rates", "Rates for the same tenure can differ between providers."],
      ["Split into several deposits", "Deposits that mature at different times give you access to money without breaking all of them."],
      ["Check early-withdrawal rules", "Breaking a deposit early usually lowers the rate."],
      ["Submit Form 15G or 15H if eligible", "It can stop TDS when your total income is below the taxable limit."],
      ["Check deposit insurance", "Bank deposits are insured by DICGC up to ₹5 lakh per depositor per bank."],
    ] },
    faq: [...base.faq, ...investmentFaq],
    articles: ["prepay-or-invest"],
  };
}

function gstGuide() {
  const rates = [5, 18, 40];
  return {
    definition: "A GST calculator adds tax to a price or separates the tax from a total that already includes it.",
    features: ["It works both ways: adding GST or taking it out.", "It shows the tax and pre-tax amounts instantly.", "It is free and needs no sign-up.", "It helps you check invoices and quotes."],
    result: "It shows:",
    results: ["Pre-tax amount", "GST amount", "Tax-inclusive total"],
    steps: ["Choose GST exclusive for a price before tax or GST inclusive for a final price.", "Enter the amount and the GST rate for the transaction.", "Select Calculate GST to see the breakdown."],
    method: "In exclusive mode, GST is the base amount multiplied by the rate and divided by 100. In inclusive mode, GST is the total multiplied by the rate and divided by 100 plus the rate.",
    example: "At an example rate of 18%, ₹1,000 before GST gives ₹180 in tax and a ₹1,180 total. Starting with ₹1,180 in inclusive mode gives the same breakdown.",
    table: {
      title: "GST on ₹1,000 at Example Rates", intro: "Adding GST to ₹1,000, and taking it out of ₹1,000 that already includes it.",
      head: ["Rate", "GST added", "Total with GST", "GST inside ₹1,000", "Price before GST"],
      rows: rates.map((rate) => {
        const add = estimateGst({ amount: 1000, rate, inclusive: false });
        const take = estimateGst({ amount: 1000, rate, inclusive: true });
        return [`${rate}%`, money(add.tax), money(add.total), `₹${take.tax.toFixed(2)}`, `₹${take.base.toFixed(2)}`];
      }),
      note: "Rates are examples. The correct rate depends on the goods or service; check the current GST rate notification.",
    },
    factors: [
      ["Rate", "Each kind of goods or service has its own GST rate."],
      ["Inclusive or exclusive price", "Check whether the price you have already includes GST."],
      ["Place of supply", "Within a state, GST is split into CGST and SGST; between states, IGST applies."],
      ["Rounding", "Invoices may round tax to the nearest rupee or paisa."],
    ],
    tips: { title: "Tips for Checking GST on an Invoice", items: [
      ["Check the GSTIN", "A registered seller’s GSTIN should appear on the invoice."],
      ["Check the rate used", "Compare it with the rate for that item."],
      ["Check the split", "CGST plus SGST, or IGST, should equal the total GST."],
      ["Keep invoices", "Registered businesses need them to claim input tax credit."],
    ] },
    limits: "This calculator takes the rate you enter. It does not determine the correct classification, tax rate or invoice treatment.",
    faq: [
      ["Can I start with a GST-inclusive amount?", "Yes. Select GST inclusive and enter the full amount shown on the invoice."],
      ["Does the calculator split GST into components?", "It displays the combined tax amount. Within a state it is usually shared equally between CGST and SGST."],
      ["How do I find the GST rate for an item?", "Check the GST rate schedules on the official GST portal or ask a tax professional."],
      ["Does the calculator store what I enter?", "No. The figures stay in your browser and are not saved."],
    ],
    articles: [],
  };
}

function sipGuide(daily) {
  const frequency = daily ? "day" : "month";
  const periods = daily ? 365 : 12;
  const rate = 0.12 / periods;
  const payment = daily ? 100 : 1000;
  const tableAmount = daily ? 100 : 5000;
  return {
    definition: daily ? "The Daily SIP Calculator projects the value of daily contributions at an assumed annual return." :
      "The SIP Calculator projects monthly, yearly or one-time investments and estimates what to contribute for a goal.",
    features: ["It projects the value of regular investing over time.", daily ? "It shows how small daily amounts add up." : "It adds a yearly step-up and can work back from a goal.",
      "It is free and needs no sign-up.", "It helps you compare return assumptions and periods."],
    result: "It compares the projected value with the money you contributed:",
    results: ["Total invested", "Estimated returns", "Projected value"],
    steps: [daily ? "Enter your daily contribution." : "Choose a frequency and enter your investment amount or target.",
      "Enter an annual return assumption and the number of years.", daily ? "Compare projected values across different rates." : "Compare a fixed contribution with one that increases each year."],
    method: daily ? "Contributions are made at day end and compound at a constant daily rate. The model uses 365 days per year." :
      "Recurring payments are made at the end of each period. Step-up increases start each new investment year. A one-time investment begins at the start of the term. Goal mode uses the same model to estimate the starting contribution.",
    example: `${money(payment)} per ${frequency} for a year at an assumed 12% annual return projects to about ${money(payment * Math.expm1(periods * Math.log1p(rate)) / rate)} on contributions of ${money(payment * periods)}.`,
    table: {
      title: `${daily ? "Daily SIP" : "SIP"} Returns by Investment Period`,
      intro: `${money(tableAmount)} a ${frequency} at an assumed 12% annual return.`,
      head: ["Period", "Total invested", "Projected value", "Estimated gain"],
      rows: [5, 10, 15, 20, 25].map((years) => {
        const r = projectInvestment({ amount: tableAmount, annualRate: 12, years, frequency: periods });
        return [`${years} years`, shortMoney(r.invested), shortMoney(r.total), shortMoney(r.total - r.invested)];
      }),
      note: "Returns are an assumption, not a promise. Market-linked investments can lose value.",
    },
    factors: [
      ["Amount", "More invested each period means a larger corpus."],
      ["Period", "Compounding has the biggest effect in later years, so time matters most."],
      ["Return", "A small change in the return assumption changes the result a lot over long periods."],
      ["Step-up", "Raising the contribution each year grows the corpus faster."],
      ["Costs and tax", "Expense ratios, exit loads and tax reduce what you keep."],
    ],
    tips: { title: "Tips for Investing Through a SIP", items: [
      ["Start early", "A longer period does more of the work than a larger amount."],
      ["Increase with your income", "A yearly step-up keeps your investing in line with your pay."],
      ["Use a realistic return", "Test a lower return as well as a higher one."],
      ["Stay invested", "Stopping during a fall can lock in losses."],
      ["Check costs", "Direct plans usually have lower expense ratios than regular plans."],
    ] },
    limits: "Actual returns fluctuate. Fees, taxes and missed contributions can change the outcome.",
    faq: [
      ["Is the projected return guaranteed?", "No. The calculator assumes a constant rate so you can compare scenarios."],
      ["What happens if I enter a 0% return?", "The projection equals the total contributions."],
      ["Can I change or stop a SIP?", "Usually yes. Fund houses let you pause, change or stop a SIP; check the scheme’s rules and any exit load."],
      ["Does the calculator store what I enter?", "No. The figures stay in your browser and are not saved."],
    ],
    articles: ["prepay-or-invest"],
  };
}

function mutualFundGuide() {
  const example = estimateMutualFund({ amount: 10000, annualRate: 12, years: 15, expenseRatio: 1, sip: true });
  return {
    definition: "A mutual fund calculator projects a monthly SIP or a lump sum at an assumed return and shows how the scheme's expense ratio reduces the final value.",
    features: ["It projects a SIP or a lump sum.", "It shows what the expense ratio costs you in rupees.", "It is free and needs no sign-up.", "It helps you compare direct and regular plans."],
    result: "It shows:",
    results: ["Amount invested", "Value after costs", "Value at the full return, with no expense ratio"],
    steps: ["Choose Monthly SIP or Lump sum and enter the amount.", "Set the investment period and the expected annual return.", "Enter the scheme's total expense ratio from its factsheet and compare the two values."],
    method: "The calculator runs the same projection twice: once at the return you enter and once at that return minus the expense ratio. The gap between the two is the estimated cost of the expense ratio.",
    example: `₹10,000 a month for 15 years at 12% projects to about ${money(example.grossValue)}. With a 1% expense ratio it projects to about ${money(example.netValue)}, a difference of ${money(example.cost)}.`,
    table: {
      title: "What the Expense Ratio Costs Over 15 Years", intro: "₹10,000 a month for 15 years at an assumed 12% return before costs.",
      head: ["Expense ratio", "Value after costs", "Cost of the expense ratio"],
      rows: [0.5, 1, 1.5, 2].map((expenseRatio) => {
        const r = estimateMutualFund({ amount: 10000, annualRate: 12, years: 15, expenseRatio, sip: true });
        return [`${expenseRatio}%`, shortMoney(r.netValue), shortMoney(r.cost)];
      }),
      note: "Returns are an assumption, not a promise. Exit loads and tax are not included.",
    },
    factors: [
      ["Expense ratio", "Charged every year on the fund’s value, so its effect grows over time."],
      ["Return", "Fund returns vary year to year."],
      ["Period", "The longer you stay, the bigger the effect of both returns and costs."],
      ["SIP or lump sum", "A lump sum is invested for the whole period; SIP money goes in over time."],
    ],
    tips: { title: "Tips for Choosing a Mutual Fund", items: [
      ["Compare expense ratios", "Between similar schemes, a lower ratio leaves more for you."],
      ["Consider direct plans", "They usually cost less than regular plans of the same scheme."],
      ["Match the fund to your goal", "Equity for long goals, debt for shorter ones, by your risk comfort."],
      ["Read the factsheet", "It lists the expense ratio, exit load and portfolio."],
    ] },
    limits: "Returns change from year to year and are not guaranteed. Exit loads, taxes and the fund's actual performance are not included.",
    faq: [
      ["Where do I find a fund's expense ratio?", "It is published in the scheme's factsheet and on the fund house's website. Direct plans usually have a lower expense ratio than regular plans of the same scheme."],
      ["How is this different from the SIP calculator?", "The SIP calculator focuses on contribution step-ups and goals. This one shows the effect of fund costs on the same investment."],
      ...investmentFaq,
    ],
    articles: ["prepay-or-invest"],
  };
}

function recurringGuide() {
  const example = estimateRecurringDeposit({ monthly: 5000, annualRate: 7, months: 36 });
  return {
    definition: "A recurring deposit calculator estimates the maturity value of a fixed amount saved every month at a bank or post office.",
    features: ["It shows the maturity value of monthly saving.", "It separates deposits from interest.", "It is free and needs no sign-up.", "It helps you pick a monthly amount for a goal."],
    result: "It shows:",
    results: ["Total deposited", "Estimated interest", "Maturity value"],
    steps: ["Enter the monthly deposit.", "Enter the annual interest rate offered for your tenure.", "Choose the tenure in months and compare the maturity value."],
    method: "Each monthly deposit earns interest compounded every quarter for the months it remains invested. The first deposit earns for the full tenure and the last for one month.",
    example: `₹5,000 a month for 36 months at 7% gives an estimated maturity value of ${money(example.maturity)}, including about ${money(example.interest)} of interest.`,
    table: {
      title: "Recurring Deposit Maturity Value by Tenure", intro: "₹5,000 a month at an example rate of 7% a year.",
      head: ["Tenure", "Total deposited", "Interest", "Maturity value"],
      rows: [12, 24, 36, 60].map((months) => { const r = estimateRecurringDeposit({ monthly: 5000, annualRate: 7, months }); return [tenureLabel(months), money(r.invested), money(r.interest), money(r.maturity)]; }),
      note: "Compounded quarterly, before tax. Rates differ by provider and tenure.",
    },
    factors: [
      ["Monthly amount", "The maturity value grows with the amount saved."],
      ["Interest rate", "Fixed when you open the deposit."],
      ["Tenure", "Longer deposits earn more interest in total."],
      ["Missed instalments", "Can lead to penalties or early closure."],
      ["Tax", "Interest is taxable; TDS may apply above a threshold."],
    ],
    tips: { title: "Tips Before You Open a Recurring Deposit", items: [
      ["Set up auto-debit", "Avoid missed instalments and penalties."],
      ["Compare rates", "Banks and the post office offer different rates."],
      ["Match the tenure to your goal", "Plan it to mature when you need the money."],
      ["Check early-closure rules", "Closing early usually lowers the rate."],
    ] },
    limits: "Providers may round differently or credit interest on other schedules. Tax on interest and penalties for missed instalments are not included.",
    faq: [
      ["What happens if I miss an instalment?", "Many banks charge a penalty for a missed instalment and may close the deposit after several missed months. Check your bank's terms."],
      ["Is RD interest taxable?", "Yes. Interest is added to your income for tax, and banks may deduct TDS above the threshold."],
      ...investmentFaq,
    ],
    articles: ["prepay-or-invest"],
  };
}

function npsGuide() {
  const settings = { monthly: 5000, annualRate: 10, stepUp: 5, annuityShare: 40, annuityRate: 6 };
  const example = estimateNps({ ...settings, age: 30 });
  return {
    definition: "An NPS calculator estimates the National Pension System corpus at age 60 and splits it into a lump sum and an annuity that pays a monthly pension.",
    features: ["It estimates your corpus at 60.", "It shows the lump sum and the monthly pension.", "It includes a yearly increase in contributions.", "It is free and needs no sign-up."],
    result: "It shows:",
    results: ["Total contributed", "Corpus at 60", "Lump sum and annuity amount", "Estimated monthly pension"],
    steps: ["Enter your monthly contribution and current age.", "Set the expected return and any yearly increase in contributions.", "Choose the share of the corpus used for an annuity and an annuity rate, then compare the pension."],
    method: "Monthly contributions compound at a constant return until age 60. The annuity share of the corpus is multiplied by the annuity rate and divided by 12 to estimate the monthly pension.",
    example: `₹5,000 a month from age 30, rising 5% a year at a 10% return, builds an estimated corpus of ${money(example.corpus)}. Using 40% for an annuity at 6% gives a pension of about ${money(example.pension)} a month.`,
    table: {
      title: "NPS Corpus and Pension by Starting Age", intro: "₹5,000 a month, rising 5% a year, at an assumed 10% return; 40% used for an annuity at 6%.",
      head: ["Starting age", "Total contributed", "Corpus at 60", "Lump sum", "Monthly pension"],
      rows: [25, 30, 35, 40, 45].map((age) => { const r = estimateNps({ ...settings, age }); return [`${age}`, shortMoney(r.invested), shortMoney(r.corpus), shortMoney(r.lumpSum), money(r.pension)]; }),
      note: "Returns and annuity rates are assumptions. Withdrawal rules are set by PFRDA and can change.",
    },
    factors: [
      ["Starting age", "Starting earlier gives contributions more years to grow."],
      ["Contribution and step-up", "Higher and rising contributions build a larger corpus."],
      ["Return", "Depends on your choice of equity, corporate bond and government bond funds."],
      ["Annuity share and rate", "Decide the size of your monthly pension."],
    ],
    tips: { title: "Tips for Planning with NPS", items: [
      ["Start early", "Even small amounts grow a lot over 25 to 30 years."],
      ["Raise contributions with pay", "A yearly step-up keeps your pension on track."],
      ["Review your fund choice", "Choose an equity share that suits your age and risk."],
      ["Check tax rules", "Some NPS contributions qualify for deductions; check the rules for your tax regime."],
    ] },
    limits: "Withdrawal and annuity rules are set by PFRDA and can change. Actual returns depend on your scheme choices and markets, and annuity rates vary by provider.",
    faq: [
      ["Can I withdraw the whole corpus at 60?", "Part of the corpus must normally be used to buy an annuity. The minimum share is set by PFRDA rules, so check the current rule for your account type."],
      ["Is the pension taxable?", "Annuity income is taxed as income in the year you receive it."],
      ...investmentFaq,
    ],
    articles: ["prepay-or-invest"],
  };
}

function rewardsGuide() {
  const categories = [{ spend: 15000, rate: 1 }, { spend: 8000, rate: 2 }, { spend: 5000, rate: 4 }];
  const example = estimateCardRewards({ categories, pointValue: 0.25, annualFee: 500 });
  return {
    definition: "A credit card rewards calculator estimates how much your reward points are worth over a year, after the card's annual fee.",
    features: ["It values your points in rupees.", "It subtracts the annual fee.", "It shows the reward rate on your spend.", "It helps you compare cards on your own spending."],
    result: "It shows:",
    results: ["Points earned in a year", "Rupee value of the points", "Net value after the annual fee", "Net value as a share of spend"],
    steps: ["Enter your monthly spend in each category.", "Enter the points the card gives per ₹100 in each category.", "Enter what one point is worth when redeemed and the annual fee."],
    method: "Monthly spend in each category is multiplied by 12, divided by 100 and multiplied by that category's earn rate. The points are valued at the rupee value you enter, and the annual fee is subtracted.",
    example: `₹15,000 a month at 1 point, ₹8,000 at 2 points and ₹5,000 at 4 points per ₹100 earns ${count.format(example.points)} points a year. At ₹0.25 a point that is worth ${money(example.value)}, or ${money(example.net)} after a ₹500 fee.`,
    table: {
      title: "What the Same Points Are Worth", intro: `The example spend above earns ${count.format(example.points)} points a year. Their value depends on how you redeem them.`,
      head: ["Value per point", "Value of points", "Net after ₹500 fee", "Net reward rate"],
      rows: [0.1, 0.25, 0.5, 1].map((pointValue) => { const r = estimateCardRewards({ categories, pointValue, annualFee: 500 }); return [`₹${pointValue.toFixed(2)}`, money(r.value), money(r.net), `${r.effectiveRate.toFixed(2)}%`]; }),
      note: "Point values are examples. Check the card’s redemption options.",
    },
    factors: [
      ["Spend by category", "Cards earn more in some categories than others."],
      ["Earn rate", "Points per ₹100 in each category."],
      ["Redemption value", "The same points can be worth different amounts for flights, vouchers or statement credit."],
      ["Annual fee", "Subtracts from the value; some cards waive it above a spend level."],
      ["Caps and exclusions", "Many cards cap rewards or exclude fuel, rent or wallet loads."],
    ],
    tips: { title: "Tips for Getting Value from Rewards", items: [
      ["Pay the full bill every month", "Interest on a carried balance costs far more than rewards earn."],
      ["Pick a card for your biggest spends", "Match the card’s best categories to where you spend most."],
      ["Redeem for the best value", "Compare redemption options before you use points."],
      ["Watch expiry dates", "Unused points may expire."],
    ] },
    limits: "Cards cap rewards, exclude some categories and value points differently for flights, vouchers or statement credit. Check the card's reward terms.",
    faq: [
      ["Should I pick a card only on rewards?", "Rewards matter only if you pay the full bill each month. Interest on a carried balance costs far more than the points are worth."],
      ["Why is my point value different?", "The same points can be worth more on one redemption, such as air miles, than on another, such as vouchers. Use the value of the option you will actually use."],
      ["Does the calculator store what I enter?", "No. The figures stay in your browser and are not saved."],
    ],
    articles: ["reading-your-credit-report"],
    cta: { title: "Keep your credit healthy", points: ["Understand your credit score", "See what affects it"], label: "Learn about credit scores", href: "/marketplace/credit-score" },
  };
}

// ---------------------------------------------------------------- Assembly

const planCta = { title: "Plan with free guides", points: ["Short, practical guides", "Loans, credit and planning"], label: "Browse guides", href: "/marketplace/learn" };

function baseGuide({ slug, name, type }) {
  if (type === "emi") return emiGuide(slug, name);
  if (type === "eligibility") return eligibilityGuide(slug, name);
  if (type === "prepayment") return prepaymentGuide(slug, name);
  if (type === "deposit") return depositGuide(slug === "post-office-fd");
  if (type === "gst") return gstGuide();
  if (type === "sip" || type === "daily") return sipGuide(type === "daily");
  if (type === "mutual-fund") return mutualFundGuide();
  if (type === "recurring") return recurringGuide();
  if (type === "nps") return npsGuide();
  if (type === "rewards") return rewardsGuide();
  return null;
}

export function guideFor(calculator) {
  const guide = baseGuide(calculator);
  if (!guide) return null;
  const loan = ["emi", "eligibility", "prepayment"].includes(calculator.type);
  const group = calculatorGroups.find(({ tools }) => tools.some(({ slug }) => slug === calculator.slug));
  const pool = group ? group.tools : calculatorGroups.find(({ title }) => title.startsWith("Loan EMI")).tools;
  const related = pool.filter(({ slug }) => slug !== calculator.slug).slice(0, 6).map(({ slug, name }) => [name, calculatorPath(slug)]);
  return { ...guide, name: calculator.name, cta: guide.cta ?? planCta,
    helps: loan ? loanHelps : planHelps, related };
}
