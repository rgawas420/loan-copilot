const tool = (slug, name, type) => ({ slug, name: name + " Calculator", type });

export const calculatorGroups = [
  { title: "Investment & other calculators", icon: "↗", tools: [
    tool("fixed-deposit", "Fixed Deposit", "deposit"), tool("post-office-fd", "Post Office FD", "deposit"), tool("gst", "GST", "gst"),
    tool("sip", "SIP", "sip"), tool("daily-sip", "Daily SIP", "daily"),
    tool("mutual-fund", "Mutual Fund", "mutual-fund"), tool("recurring-deposit", "Recurring Deposit", "recurring"),
    tool("nps", "NPS", "nps"), tool("credit-card-rewards", "Credit Card Rewards", "rewards"),
  ] },
  { title: "Loan EMI calculators", icon: "%", tools: [
    ...[
      ["personal-loan", "Personal Loan"], ["home-loan", "Home Loan"], ["business-loan", "Business Loan"],
      ["gold-loan", "Gold Loan"], ["two-wheeler-loan", "Two Wheeler Loan"],
      ["loan-against-property", "Loan Against Property"], ["term-loan", "Term Loan"],
      ["tractor-loan", "Tractor Loan"], ["mudra-loan", "Mudra Loan"],
      ["car-loan", "Car Loan"], ["education-loan", "Education Loan"],
    ].map(([slug, name]) => tool(slug + "-emi", name + " EMI", "emi")),
  ] },
  { title: "Loan eligibility & prepayment", icon: "≡", tools: [
    tool("personal-loan-eligibility", "Personal Loan Eligibility", "eligibility"),
    tool("home-loan-eligibility", "Home Loan Eligibility", "eligibility"),
    tool("business-loan-eligibility", "Business Loan Eligibility", "eligibility"),
    tool("loan-against-property-eligibility", "Loan Against Property Eligibility", "eligibility"),
    tool("home-loan-prepayment", "Home Loan Prepayment", "prepayment"),
    tool("personal-loan-prepayment", "Personal Loan Prepayment", "prepayment"),
  ] },
];

export const calculatorPath = (slug) => `/marketplace/calculators/${slug}`;

/** A calculator's name in the menus: the group heading already says "calculators" (and "EMI"), so the menu drops
 * the repeated words ("Personal Loan EMI Calculator" -> "Personal Loan"). Pages keep the full name. */
export const menuName = (name) => name.replace(/( EMI)? Calculator$/, "");

// The EMI calculators with a full page of their own (LoanEmiPage.jsx); the others use the plain EmiCalculator.
export const loanEmiProfiles = {
  "personal-loan-emi": {
    name: "Personal Loan", presets: [1, 5, 10, 15, 20],
    amount: 500000, minAmount: 5000, maxAmount: 10000000,
    rate: 10, minRate: 0, maxRate: 50, months: 36, maxMonths: 84,
  },
  "home-loan-emi": {
    name: "Home Loan", presets: [50, 80, 100, 500, 1000],
    amount: 10000000, minAmount: 100000, maxAmount: 100000000,
    rate: 7.1, minRate: 6, maxRate: 30, months: 120, maxMonths: 360,
  },
  "business-loan-emi": {
    name: "Business Loan", presets: [20, 40, 60, 80, 100],
    amount: 4000000, minAmount: 100000, maxAmount: 10000000,
    rate: 10.5, minRate: 8, maxRate: 30, months: 120, maxMonths: 240,
  },
  "gold-loan-emi": {
    name: "Gold Loan", presets: [20, 40, 60, 80, 100],
    amount: 4000000, minAmount: 100000, maxAmount: 10000000,
    rate: 8, minRate: 8, maxRate: 30, months: 12, maxMonths: 36,
  },
  "mudra-loan-emi": {
    name: "Mudra Loan", presets: [0.5, 1, 5, 10, 20],
    amount: 500000, minAmount: 1000, maxAmount: 2000000,
    rate: 10.5, minRate: 0, maxRate: 50, months: 60, maxMonths: 120,
  },
};

export function projectInvestment({ amount, annualRate, years, frequency, stepUp = 0 }) {
  if (frequency === 0) {
    return { invested: amount, total: amount * (1 + annualRate / 100) ** years };
  }
  const rate = annualRate / 100 / frequency;
  let contribution = amount;
  let invested = 0;
  let total = 0;
  for (let year = 0; year < years; year += 1) {
    for (let period = 0; period < frequency; period += 1) {
      total = total * (1 + rate) + contribution;
      invested += contribution;
    }
    contribution *= 1 + stepUp / 100;
  }
  return { invested, total };
}

export function estimateGst({ amount, rate, inclusive }) {
  const enteredPaise = Math.round(amount * 100);
  const taxPaise = Math.round(enteredPaise * rate / (inclusive ? 100 + rate : 100));
  const basePaise = inclusive ? enteredPaise - taxPaise : enteredPaise;
  return { base: basePaise / 100, tax: taxPaise / 100, total: (basePaise + taxPaise) / 100 };
}

export function estimateFixedDeposit({ amount, annualRate, months, payout }) {
  const rate = annualRate / 100;
  if (payout === "annual") {
    const regularPayout = amount * Math.expm1(4 * Math.log1p(rate / 4));
    const interest = regularPayout * months / 12;
    return { interest, total: amount + interest, maturity: amount, regularPayout };
  }
  const cumulative = payout === "cumulative";
  const interest = cumulative
    ? amount * Math.expm1((months / 3) * Math.log1p(rate / 4))
    : amount * rate * months / 12;
  return {
    interest,
    total: amount + interest,
    maturity: cumulative ? amount + interest : amount,
    regularPayout: cumulative ? 0 : amount * rate / (payout === "monthly" ? 12 : 4),
  };
}

export function annuityFactor(rate, periods) {
  return rate === 0 ? periods : -Math.expm1(-periods * Math.log1p(rate)) / rate;
}

export function emiSchedule({ amount, annualRate, months }) {
  const rate = annualRate / 1200;
  const emi = amount / annuityFactor(rate, months);
  let balance = amount;
  return Array.from({ length: months }, (_, index) => {
    const interest = balance * rate;
    const principal = index === months - 1 ? balance : Math.min(balance, emi - interest);
    balance -= principal;
    return { month: index + 1, payment: principal + interest, principal, interest, balance };
  });
}

export const loanEligibilityAssumptions = {
  debtShare: 0.5,
  maxAgeAtRepayment: 70,
  propertyShare: 0.8,
};

export function estimateLoanEligibility({ age, desired, income, existingEmi, annualRate, tenure, propertyValue = null,
  propertyShare = loanEligibilityAssumptions.propertyShare }) {
  const { debtShare, maxAgeAtRepayment } = loanEligibilityAssumptions;
  const months = Math.min(tenure, Math.max(0, (maxAgeAtRepayment - age) * 12));
  const budget = Math.max(0, income * debtShare - existingEmi);
  const factor = annuityFactor(annualRate / 1200, months);
  const propertyLimit = propertyValue === null ? Infinity : propertyValue * propertyShare;
  const principal = Math.floor(Math.min(desired, budget * factor, propertyLimit));
  const emi = principal > 0 ? principal / factor : 0;
  const interest = Math.max(0, emi * months - principal);
  return { principal, emi, interest, total: principal + interest, months };
}

export function estimatePrepayment({ balance, payment, annualRate, months }) {
  const rate = annualRate / 1200;
  const factor = annuityFactor(rate, months);
  const existingEmi = balance / factor;
  const remaining = balance - payment;
  const reducedEmi = remaining / factor;
  const baseInterest = Math.max(0, existingEmi * months - balance);
  const reducedInterest = Math.max(0, reducedEmi * months - remaining);
  let outstanding = remaining;
  let interest = 0;
  let periods = 0;
  while (periods < months && outstanding > 0.000001) {
    const charge = outstanding * rate;
    interest += charge;
    outstanding = Math.max(0, outstanding + charge - existingEmi);
    periods += 1;
  }
  return {
    existingEmi,
    reducedEmi,
    months: periods,
    emiInterestSaved: Math.max(0, baseInterest - reducedInterest),
    tenureInterestSaved: Math.max(0, baseInterest - interest),
  };
}

// Mutual fund: the same projection run at the gross return and at the return
// left after the scheme's annual expense ratio.
export function estimateMutualFund({ amount, annualRate, years, expenseRatio, sip }) {
  const settings = { amount, years, frequency: sip ? 12 : 0 };
  const gross = projectInvestment({ ...settings, annualRate });
  const net = projectInvestment({ ...settings, annualRate: Math.max(0, annualRate - expenseRatio) });
  return { invested: net.invested, grossValue: gross.total, netValue: net.total, cost: Math.max(0, gross.total - net.total) };
}

// Recurring deposit: one instalment at the start of each month, every
// instalment compounded quarterly for the months it stays deposited.
export function estimateRecurringDeposit({ monthly, annualRate, months }) {
  const quarterly = Math.log1p(annualRate / 400);
  let maturity = 0;
  for (let left = months; left > 0; left -= 1) maturity += monthly * Math.exp(left / 3 * quarterly);
  const invested = monthly * months;
  return { invested, interest: maturity - invested, maturity };
}

// NPS: monthly contributions (raised each year by stepUp %) until the
// retirement age, then part of the corpus buys an annuity.
export function estimateNps({ monthly, age, retireAt = 60, annualRate, stepUp = 0, annuityShare, annuityRate }) {
  const rate = annualRate / 1200;
  let contribution = monthly;
  let invested = 0;
  let corpus = 0;
  for (let year = age; year < retireAt; year += 1) {
    for (let month = 0; month < 12; month += 1) {
      corpus = corpus * (1 + rate) + contribution;
      invested += contribution;
    }
    contribution *= 1 + stepUp / 100;
  }
  const annuity = corpus * annuityShare / 100;
  return { invested, corpus, annuity, lumpSum: corpus - annuity, pension: annuity * annuityRate / 1200 };
}

// Credit card rewards: points earned per ₹100 in each spend category,
// valued at a rupee value per point, less the annual fee.
export function estimateCardRewards({ categories, pointValue, annualFee }) {
  const points = categories.reduce((sum, { spend, rate }) => sum + spend * 12 / 100 * rate, 0);
  const spend = categories.reduce((sum, { spend: monthly }) => sum + monthly * 12, 0);
  const value = points * pointValue;
  const net = value - annualFee;
  return { points, spend, value, net, effectiveRate: spend ? net / spend * 100 : 0 };
}

// Credit card bill: paying only the minimum due each month with no new spend.
// Interest is charged on the balance carried forward, with GST on that interest.
export function estimateCardRepayment({ balance, monthlyRate, minPercent, minFloor = 200, gst = 18 }) {
  const charge = monthlyRate / 100 * (1 + gst / 100);
  const minimumDue = (owed) => Math.min(owed, Math.max(owed * minPercent / 100, minFloor));
  const firstMinimum = minimumDue(balance);
  let owed = balance;
  let months = 0;
  let interest = 0;
  while (owed > 0.5 && months < 600) {
    owed -= minimumDue(owed);
    const added = owed * charge;
    interest += added;
    owed += added;
    months += 1;
  }
  return { firstMinimum, oneCycleInterest: (balance - firstMinimum) * charge, months, interest, paid: balance + interest, finished: owed <= 0.5 };
}
