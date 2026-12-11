const tool = (slug, name, type) => ({ slug, name: name + " Calculator", type });

export const calculatorGroups = [
  { title: "Investment calculators", icon: "↗", tools: [
    tool("fixed-deposit", "Fixed Deposit", "deposit"), tool("gst", "GST", "gst"),
    tool("sip", "SIP", "sip"), tool("daily-sip", "Daily SIP", "daily"),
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
    tool("home-loan-prepayment", "Home Loan Prepayment", "prepayment"),
    tool("personal-loan-prepayment", "Personal Loan Prepayment", "prepayment"),
  ] },
];

export const calculatorPath = (slug) => `/marketplace/calculators/${slug}`;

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

export function estimateLoanEligibility({ age, desired, income, existingEmi, annualRate, tenure, propertyValue = null }) {
  const { debtShare, maxAgeAtRepayment, propertyShare } = loanEligibilityAssumptions;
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
