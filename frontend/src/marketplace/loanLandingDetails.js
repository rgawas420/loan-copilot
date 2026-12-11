const installmentNote = "Use the planner to compare a fixed instalment loan. Ask the lender for a schedule that reflects this product’s repayment terms.";

export const loanLandingDetails = {
  "personal-loan": {
    calculator: "personal-loan-emi",
    documents: ["Identity and address proof", "Recent bank statements and proof of income", "Details of current loans and monthly repayments"],
    options: ["personal-loan-balance-transfer", "debt-consolidation-loan", "personal-loan-for-salaried"],
  },
  "home-loan": {
    calculator: "home-loan-emi",
    documents: ["Identity and address proof", "Recent income and bank statements", "Property title and sale documents", "Approved plans or cost estimates for construction or renovation"],
    options: ["home-loan-balance-transfer", "home-construction-loan", "top-up-home-loan"],
  },
  "loan-against-property": {
    calculator: "loan-against-property-emi",
    documents: ["Identity and address proof", "Recent income records and bank statements", "Ownership and title documents for the property"],
    options: ["loan-against-car", "gold-loan", "car-loan"],
  },
};

export const loanTopicDetails = {
  "term-loan": { calculator: "term-loan-emi" },
  "mudra-loan": { calculator: "mudra-loan-emi" },
  "personal-overdraft": { note: installmentNote },
  "flexi-loan": { note: installmentNote },
  "loan-on-credit-card": { note: installmentNote },
  "loan-against-car": { document: "Vehicle registration, insurance and any existing finance details", calculator: "car-loan-emi" },
  "micro-loan": { document: "Income or household cash-flow records and any group or guarantor details", note: installmentNote },
  "two-wheeler-loan": { document: "Dealer quote, down payment details and proof of income", calculator: "two-wheeler-loan-emi" },
  "gold-loan": { document: "Ask the lender what identity proof it accepts and how it appraises pledged gold.", calculator: "gold-loan-emi", note: installmentNote },
  "education-loan": { document: "Admission letter, course fee schedule and any co-applicant’s income records", calculator: "education-loan-emi", note: "The planner assumes repayment starts immediately. Ask the lender how interest accrues during any study-period deferral." },
  "car-loan": { document: "Dealer quote, down payment details and proof of income", calculator: "car-loan-emi" },
};
