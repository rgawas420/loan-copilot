import { calculatorPath } from "./calculators.js";
import { buildLongLoanPage, longSection } from "./longLoanBuilder.js";

// The "Other Loans" pages (Car, Two Wheeler, Gold, Education, Loan Against Car, Micro) for LongLoanPage.jsx.
// Figures are indicative; offers are samples (see longLoanBuilder.js).
const loan = (slug) => `/marketplace/loans/${slug}`;

const vehicleDocs = (extra) => [
  ["Identity and address", "PAN, Aadhaar, passport, voter ID or driving licence"],
  ["Income: salaried", "Last 3 months’ salary slips, Form 16 and 3 to 6 months of bank statements"],
  ["Income: self-employed", "Income tax returns for 2 years and 6 to 12 months of bank statements"],
  extra,
];

/* ------------------------------------------------------------------------------------------------ Car loan */
export const carLoanLong = buildLongLoanPage({
  label: "Car Loan", lower: "car loan", crumbs: [["Car Loan", null]], seoTitle: "Car Loan: interest rates, eligibility, documents and EMI",
  title: "Plan and apply for a Car Loan for new and used cars",
  copy: "Finance up to 90% or more of a new car’s on-road price, or a used car, over up to 7 years. Check how much you could borrow, compare sample offers from banks and NBFCs, and keep your documents ready before you visit the dealer.",
  quickCheck: { title: "How much car loan could you get?", incomeLabel: "Monthly take-home income (₹)", incomeWord: "income",
    income: 80000, existing: 5000, years: 5, yearOptions: [1, 2, 3, 4, 5, 6, 7], rate: 9.5, age: 32, calculator: "car-loan-emi",
    propertyShare: 0.9, propertyLabel: "On-road price of the car (₹, optional)", propertyPlaceholder: "e.g. 900000",
    propertyNote: "a loan of up to 90% of the on-road price" },
  glance: [["Interest rate", "From about 8.5% a year", "%"], ["Loan amount", "Up to 90% to 100% of the price", "₹"], ["Tenure", "Up to 7 years", "▦"]],
  promiseExtra: "your income, the car",
  offersDepend: "your income, credit score and the car",
  offers: [
    { id: "A", name: "Public sector bank, new car", rate: 8.75, fee: 0.25, max: 100, days: 3 },
    { id: "B", name: "Private bank, new car", rate: 9.25, fee: 0.5, max: 150, days: 1 },
    { id: "C", name: "Carmaker’s finance company, new car", rate: 9.5, fee: 0.5, max: 100, days: 1 },
    { id: "D", name: "Private bank, electric car", rate: 9, fee: 0.5, max: 100, days: 2 },
    { id: "E", name: "NBFC, used car", rate: 14, fee: 1.5, max: 30, days: 2 },
    { id: "F", name: "Private bank, used car", rate: 12.5, fee: 1, max: 40, days: 3 },
    { id: "G", name: "NBFC, self-employed", rate: 11.5, fee: 1, max: 75, days: 2 },
  ],
  what: [
    "A car loan pays for a new or used car, and you repay it in monthly EMIs. The car is hypothecated to the lender: it is registered in your name, but the lender’s interest is recorded on the registration certificate (RC) until the loan is closed.",
    "Because the car secures the loan, rates are lower than for personal loans. Lenders fund most of the price, and you pay the rest as a down payment. After the last EMI, you get a no-objection certificate (NOC) and have the lender’s name removed from the RC.",
  ],
  features: [
    ["Loan amount", "Up to about 90% of the on-road price for new cars; some lenders fund 100% of the ex-showroom price."],
    ["Tenure", "Usually 1 to 7 years for new cars and up to 5 years for used cars."],
    ["Interest rate", "About 8.5% to 12% for new cars at banks; used cars cost more."],
    ["Security", "The car itself, by hypothecation recorded on the RC."],
    ["Processing fee", "A flat amount or up to about 1% of the loan, plus GST."],
    ["Insurance", "Comprehensive car insurance is required, with the lender named."],
  ],
  emi: { presets: [3, 5, 8, 10, 15], start: { amount: 800000, rate: 9.5, months: 60 }, example: { rate: 9.5, amounts: [500000, 800000, 1200000, 2000000], years: [3, 5, 7] } },
  types: [
    ["New car loan", "Finance a new car from a dealer.", null],
    ["Used car loan", "Finance a pre-owned car; the lender values it first.", null],
    ["Electric car loan", "Some lenders offer lower rates on electric cars.", null],
    ["Loan against car", "Borrow against a car you already own.", loan("loan-against-car")],
    ["Top-up car loan", "Borrow more on an existing car loan with a good repayment record.", null],
    ["Car loan balance transfer", "Move your car loan to a lender with a lower rate.", null],
  ],
  compare: { title: "New car loan vs used car loan", head: ["Feature", "New car loan", "Used car loan"], rows: [
    ["Rate", "Lower, about 8.5% to 12%", "Higher, about 11% to 18%"],
    ["Amount", "Up to 90% to 100% of the price", "Up to 70% to 85% of the valued price"],
    ["Tenure", "Up to 7 years", "Up to 5 years, and the car’s age at loan end is limited"],
    ["Valuation", "The dealer’s invoice", "The lender’s own valuation"],
  ] },
  rateIntro: "Car loans are secured by the car, so rates are lower than personal loans. Your rate depends on the factors below.",
  rateFactors: [
    ["Credit score", "750 or more gets the lowest rates."], ["New or used", "New cars get lower rates."],
    ["Income and employer", "Stable income lowers the lender’s risk."], ["Down payment", "A larger down payment can bring a better rate."],
    ["Tenure", "Some lenders price longer tenures higher."], ["Car type", "Some lenders offer lower rates for electric cars."],
  ],
  rateRanges: [
    ["Public sector banks", "About 8.5% to 10.5%", "New cars; lower rates"], ["Private banks", "About 9% to 13%", "Fast approval at dealers"],
    ["Carmakers’ finance companies", "About 9% to 12%", "Offers at the dealership"], ["NBFCs", "About 11% to 18%", "Used cars and flexible profiles"],
  ],
  eligibility: [
    ["Age", "21 years or more; usually ending by 65 to 70"], ["Income", "A lender-set minimum, often ₹20,000 to ₹25,000 a month"],
    ["Work experience", "Usually 1 to 2 years for salaried; 2 to 3 years in business"], ["Credit score", "Usually 700 or more"],
    ["Used car", "The car’s age and condition within the lender’s limits"],
  ],
  amountFactors: [
    ["Car price", "Lenders fund a share of the on-road or valued price."], ["Income and EMIs", "Your EMIs must stay within a share of income."],
    ["Tenure", "A longer tenure lowers the EMI and raises the amount."], ["Credit score", "A higher score can raise the amount."],
  ],
  documents: vehicleDocs(["Car", "Proforma invoice from the dealer; for a used car, the RC, insurance and valuation report"]),
  apply: [
    "Decide the car and budget, including insurance, registration and accessories.",
    "Check your eligibility and compare offers, including the dealer’s.",
    "Apply with KYC and income documents and the proforma invoice.",
    "On sanction, the lender pays the dealer; hypothecation is recorded on the RC.",
    "After the last EMI, collect the NOC and have hypothecation removed from the RC.",
  ],
  thingsToKnow: [
    ["Dealer offers", "Compare the dealer’s finance offer with your bank’s for the same amount and tenure."],
    ["Total cost", "A lower rate with high fees or add-ons can cost more overall."],
    ["Foreclosure", "Fixed-rate car loans can carry foreclosure charges; check them."],
    ["Insurance", "You can buy insurance from any insurer, as long as the lender is named."],
    ["Closing the loan", "Collect the NOC and Form 35 and update the RC so the car is fully yours."],
  ],
  timeline: [
    ["Application", "Online, at a branch or at the dealer."], ["Credit check", "The lender checks your credit report and income."],
    ["Sanction", "Often the same day or within 1 to 2 days."], ["Payment to dealer", "The lender pays the dealer directly."],
    ["Registration", "The car is registered with the lender’s hypothecation on the RC."],
  ],
  fees: [
    ["Processing fee", "A flat fee or up to about 1% of the loan, plus GST"], ["Documentation", "Fixed charges and stamp duty"],
    ["Foreclosure", "Up to about 2% to 6% on fixed-rate loans; nil on floating-rate loans to individuals"],
    ["Penal charges", "For late EMIs; a disclosed fixed charge"], ["Hypothecation removal", "RTO fees to update the RC after closure"],
  ],
  segments: [
    ["Salaried", ["Salary slips make approval quick.", "Bank customers may get pre-approved offers."], null],
    ["Self-employed", ["Returns and bank statements are needed.", "NBFCs can be more flexible."], null],
    ["First-time buyers", ["A larger down payment helps with a thin credit history.", "A co-applicant can help."], null],
    ["Electric car buyers", ["Some lenders offer lower rates.", "Check state incentives on road tax."], null],
  ],
  choose: [
    ["Lowest total cost", "Compare APR and total repayment, including the dealer’s offer"], ["A used car", "A lender with clear used-car valuation rules"],
    ["Low EMI", "A longer tenure, accepting more total interest"], ["Plan to repay early", "A floating-rate loan or low foreclosure charges"],
  ],
  improve: [
    ["Keep a good credit score", "Pay every EMI and card bill on time."], ["Make a larger down payment", "It lowers the loan and the lender’s risk."],
    ["Lower existing EMIs", "Close small loans first."], ["Keep documents ready", "KYC, income proof and the proforma invoice."],
  ],
  faq: [
    ["How much car loan can I get?", "Usually up to 90% of the on-road price, or 100% of the ex-showroom price at some lenders, limited by your income."],
    ["What is hypothecation?", "The lender’s interest in your car, recorded on the RC until you repay. After closure, you get an NOC and have it removed."],
    ["Can I get a loan for a used car?", "Yes, at a somewhat higher rate. The lender values the car and limits its age at loan end."],
    ["Can I prepay my car loan?", "Usually yes. Fixed-rate loans may carry foreclosure charges; floating-rate loans to individuals do not."],
    ["Does using the calculators affect my credit score?", "No. They use only the figures you enter."],
  ],
  guides: [
    ["Car loan EMI calculator", "See the EMI for different amounts and tenures.", calculatorPath("car-loan-emi"), "%"],
    ["Loan against car", "Borrow against a car you already own.", loan("loan-against-car"), "↗"],
    ["Two wheeler loan", "Finance a scooter or motorcycle.", loan("two-wheeler-loan"), "▤"],
  ],
});

/* ------------------------------------------------------------------------------------------------ Two wheeler loan */
export const twoWheelerLoanLong = buildLongLoanPage({
  label: "Two Wheeler Loan", lower: "two wheeler loan", crumbs: [["Two Wheeler Loan", null]], seoTitle: "Two Wheeler Loan: interest rates, eligibility, documents and EMI",
  title: "Plan and apply for a Two Wheeler Loan for scooters and bikes",
  copy: "Finance up to 95% of a scooter, motorcycle or electric two wheeler’s on-road price over up to 4 years. Check how much you could borrow and compare sample offers before you visit the dealer.",
  quickCheck: { title: "How much two wheeler loan could you get?", incomeLabel: "Monthly take-home income (₹)", incomeWord: "income",
    income: 30000, existing: 0, years: 3, yearOptions: [1, 2, 3, 4], rate: 13, age: 28, calculator: "two-wheeler-loan-emi",
    propertyShare: 0.9, propertyLabel: "On-road price of the vehicle (₹, optional)", propertyPlaceholder: "e.g. 120000",
    propertyNote: "a loan of up to 90% of the on-road price" },
  glance: [["Interest rate", "From about 9.5% a year", "%"], ["Loan amount", "Up to 90% to 95% of the price", "₹"], ["Tenure", "Up to 3 to 4 years", "▦"]],
  promiseExtra: "your income, the vehicle",
  offers: [
    { id: "A", name: "Public sector bank", rate: 10, fee: 0.5, max: 3, days: 3 }, { id: "B", name: "Private bank", rate: 11, fee: 1, max: 5, days: 1 },
    { id: "C", name: "Two wheeler maker’s finance company", rate: 12.5, fee: 1.5, max: 3, days: 1 }, { id: "D", name: "NBFC, first-time borrower", rate: 18, fee: 2, max: 2, days: 1 },
    { id: "E", name: "Private bank, electric two wheeler", rate: 10.5, fee: 1, max: 3, days: 2 }, { id: "F", name: "NBFC, premium motorcycle", rate: 14, fee: 1.5, max: 15, days: 2 },
  ],
  what: [
    "A two wheeler loan pays for a scooter, motorcycle or electric two wheeler, repaid in monthly EMIs. The vehicle is hypothecated to the lender until the loan is closed.",
    "Approval is often quick, sometimes at the dealership itself. Lenders fund most of the on-road price, so the down payment can be small, but compare the full cost: fees and add-ons matter on a small loan.",
  ],
  features: [
    ["Loan amount", "Up to about 90% to 95% of the on-road price; higher limits for premium motorcycles."],
    ["Tenure", "Usually 1 to 4 years."], ["Interest rate", "About 9.5% to 25% a year, depending on lender and profile."],
    ["Security", "The vehicle, by hypothecation recorded on the RC."], ["Processing fee", "A flat fee or up to about 2%, plus GST."],
    ["Approval", "Often within a day, sometimes at the dealer."],
  ],
  emi: { presets: [0.5, 1, 1.5, 2, 3], start: { amount: 100000, rate: 13, months: 36 }, example: { rate: 13, amounts: [60000, 100000, 150000, 300000], years: [2, 3] } },
  types: [
    ["Scooter loan", "Finance a scooter for daily commuting.", null], ["Motorcycle loan", "Finance a commuter or premium motorcycle.", null],
    ["Electric two wheeler loan", "Some lenders offer lower rates for electric vehicles.", null], ["Used two wheeler loan", "Finance a pre-owned vehicle after valuation.", null],
  ],
  rateIntro: "Rates vary widely on two wheeler loans. Your rate depends on the factors below.",
  rateFactors: [["Credit score", "A good score gets lower rates."], ["Lender type", "Banks are usually cheaper than NBFCs."], ["Down payment", "A larger down payment can bring a better rate."], ["Income proof", "Formal income proof lowers the rate."]],
  rateRanges: [
    ["Public sector banks", "About 9.5% to 13%", "Lower rates; more paperwork"], ["Private banks", "About 10% to 18%", "Quick approval"],
    ["Makers’ finance companies", "About 11% to 20%", "Offers at the dealership"], ["NBFCs", "About 14% to 28%", "First-time and informal-income borrowers"],
  ],
  eligibility: [["Age", "18 to 21 years or more, by lender; ending by 60 to 65"], ["Income", "A lender-set minimum, often ₹10,000 to ₹15,000 a month"], ["Credit score", "Some lenders accept first-time borrowers"], ["Driving licence", "Usually needed"]],
  amountFactors: [["Vehicle price", "Lenders fund a share of the on-road price."], ["Income", "Your EMI must fit your income."], ["Tenure", "A longer tenure lowers the EMI."]],
  documents: vehicleDocs(["Vehicle", "Proforma invoice from the dealer and a driving licence"]),
  apply: ["Choose the vehicle and your down payment.", "Compare the dealer’s offer with a bank’s.", "Apply with KYC and income proof.", "The lender pays the dealer; hypothecation goes on the RC.", "After the last EMI, collect the NOC and update the RC."],
  thingsToKnow: [["Total cost", "On a small loan, fees and add-ons can matter more than the rate."], ["Foreclosure", "Check charges for early closure."], ["Insurance", "Buy from any insurer, with the lender named."], ["Closing the loan", "Get the NOC and update the RC."]],
  timeline: [["Application", "Often at the dealer."], ["Credit check", "Minutes to hours."], ["Sanction", "Often the same day."], ["Payment to dealer", "Directly by the lender."], ["Registration", "With hypothecation on the RC."]],
  fees: [["Processing fee", "Flat or up to about 2%, plus GST"], ["Documentation", "Fixed charges and stamp duty"], ["Foreclosure", "Up to about 3% to 5% on fixed-rate loans"], ["Penal charges", "For late EMIs; a disclosed fixed charge"]],
  segments: [
    ["Students and first jobs", ["Some lenders accept first-time borrowers.", "A co-applicant can help."], null],
    ["Delivery and gig workers", ["Bank statements can show income.", "Electric two wheelers can cut running costs."], null],
    ["Salaried", ["Salary slips make approval quick.", "Compare with your bank’s offer."], null],
  ],
  choose: [["Lowest total cost", "Compare APR and total repayment"], ["No credit history", "A lender that accepts first-time borrowers, or a co-applicant"], ["Low EMI", "A longer tenure, accepting more interest"]],
  improve: [["Keep a good credit score", "Pay every bill on time."], ["Make a larger down payment", "It lowers the loan."], ["Show income proof", "Salary slips or bank statements help."]],
  faq: [
    ["How much two wheeler loan can I get?", "Usually up to 90% to 95% of the on-road price, limited by your income."],
    ["Can I get a two wheeler loan without a credit history?", "Some lenders accept first-time borrowers, often with a larger down payment or a co-applicant."],
    ["How fast is approval?", "Often within a day, sometimes at the dealership."],
    ["Does using the calculators affect my credit score?", "No. They use only the figures you enter."],
  ],
  guides: [
    ["Two wheeler loan EMI calculator", "See the EMI for different amounts and tenures.", calculatorPath("two-wheeler-loan-emi"), "%"],
    ["Car loan", "Finance a new or used car.", loan("car-loan"), "↗"],
    ["Personal loan", "An unsecured alternative for small amounts.", "/marketplace/personal-loan", "₹"],
  ],
});

/* ------------------------------------------------------------------------------------------------ Gold loan */
// RBI loan-to-value caps on gold loans by loan size, as applied from April 2026: 85% up to ₹2.5 lakh, 80% above that
// up to ₹5 lakh, 75% above ₹5 lakh. Confirm with the lender. From a gold value, the slab boundaries cap the amount.
export function goldLoanFor(value) {
  if (value * 0.85 <= 250000) return value * 0.85;
  if (value * 0.8 <= 250000) return 250000;
  if (value * 0.8 <= 500000) return value * 0.8;
  if (value * 0.75 <= 500000) return 500000;
  return value * 0.75;
}

export const goldLoanLong = buildLongLoanPage({
  label: "Gold Loan", lower: "gold loan", crumbs: [["Gold Loan", null]], seoTitle: "Gold Loan: interest rates, per gram value, eligibility and EMI",
  title: "Get a Gold Loan against your jewellery, often the same day",
  copy: "Borrow against gold jewellery with minimal documents and quick disbursal. Estimate what your gold could fetch, compare sample offers from banks and NBFCs, and understand repayment and auction rules before you pledge.",
  quickCheck: { kind: "gold", title: "How much could your gold fetch?", rate: 10, months: 12, monthOptions: [3, 6, 12, 24, 36], loanFor: goldLoanFor,
    calculator: "gold-loan-emi", ltvNote: "Assumes RBI’s limits of 85% of the gold’s value up to ₹2.5 lakh, 80% up to ₹5 lakh and 75% above." },
  glance: [["Interest rate", "From about 8.5% a year", "%"], ["Loan amount", "Up to 75% to 85% of gold value", "₹"], ["Tenure", "Up to 12 to 36 months", "▦"]],
  promiseExtra: "the gold’s weight and purity",
  offersDepend: "the gold’s value, the loan amount and the scheme",
  offers: [
    { id: "A", name: "Public sector bank, agricultural or personal", rate: 8.75, fee: 0.5, max: 50, days: 1 },
    { id: "B", name: "Private bank, gold loan", rate: 9.5, fee: 1, max: 100, days: 1 },
    { id: "C", name: "Gold loan NBFC, standard scheme", rate: 12, fee: 1, max: 100, days: 1 },
    { id: "D", name: "Gold loan NBFC, high-value scheme", rate: 18, fee: 0.5, max: 100, days: 1 },
    { id: "E", name: "Small finance bank", rate: 11.5, fee: 1, max: 25, days: 1 },
    { id: "F", name: "Private bank, gold overdraft", rate: 10.5, fee: 1, max: 50, days: 2 },
  ],
  what: [
    "A gold loan is a secured loan against gold jewellery you pledge with the lender. The lender tests the purity, values the gold and lends a share of that value, often within an hour, with very few documents.",
    "You can repay through EMIs, by paying interest monthly and the principal at the end, or in one bullet payment of principal and interest at the end of the term. When you close the loan, the lender returns your gold; if you do not repay, it can auction the gold after giving you notice.",
  ],
  features: [
    ["Loan amount", "A share of the gold’s value: up to 85% for small loans, falling to 75% for larger ones."],
    ["Tenure", "Usually up to 12 months for bullet repayment; up to 36 months with EMIs at some lenders."],
    ["Interest rate", "About 8.5% to 27% a year; banks are usually cheaper than NBFCs."],
    ["Documents", "KYC; income proof is usually not needed for smaller loans."],
    ["Credit score", "Matters less than for unsecured loans, as the gold secures the loan."],
    ["Repayment", "EMI, interest-only with principal at the end, or bullet repayment."],
  ],
  emi: { presets: [0.5, 1, 2, 3, 5], start: { amount: 200000, rate: 10, months: 12 }, example: { rate: 10, amounts: [50000, 100000, 250000, 500000], years: [1, 2] },
    intro: "For an EMI gold loan, enter the amount, rate and months. For bullet repayment, the interest for the term is paid with the principal at the end." },
  types: [
    ["EMI gold loan", "Repay principal and interest in monthly EMIs.", null], ["Interest-only gold loan", "Pay interest monthly and the principal at the end.", null],
    ["Bullet gold loan", "Repay principal and interest together at the end, usually within 12 months.", null],
    ["Gold overdraft", "A limit against your gold; interest only on what you use.", null],
    ["Agricultural gold loan", "For farming needs, often at concessional rates from banks.", null],
    ["Business gold loan", "Working capital for small businesses against gold.", "/marketplace/business-loan"],
  ],
  rateIntro: "Gold loan rates depend more on the lender and scheme than on your profile. Your rate depends on the factors below.",
  rateFactors: [["Lender type", "Banks are usually cheaper than NBFCs."], ["Share of value borrowed", "Borrowing a smaller share of the gold’s value can bring a lower rate."], ["Scheme and repayment type", "Bullet and interest-only schemes are priced differently from EMIs."], ["Loan amount", "Larger loans can get better rates."]],
  rateRanges: [
    ["Public sector banks", "About 8.5% to 11%", "Lower rates; agricultural gold loans"], ["Private banks", "About 9% to 17%", "Quick disbursal; overdraft options"],
    ["Gold loan NBFCs", "About 11% to 27%", "Many schemes; fast service"], ["Small finance banks", "About 10% to 20%", "Smaller towns"],
  ],
  eligibility: [["Age", "18 years or more"], ["Gold", "Jewellery of 18 to 24 carat; coins only within the lender’s limits"], ["Documents", "KYC; income proof for larger loans at some lenders"], ["Ownership", "You must own the gold you pledge"]],
  amountFactors: [["Gold weight", "Only the gold content counts; stones and other metals are excluded."], ["Purity", "Higher purity raises the value per gram."], ["Gold price", "Lenders use a recent average market price."], ["Loan size slab", "RBI caps the loan at 75% to 85% of the value, by loan size."]],
  documents: [["Identity and address", "PAN, Aadhaar, passport, voter ID or driving licence"], ["Gold", "The jewellery itself; purchase bills help if you have them"], ["Larger loans", "Some lenders ask for income proof or PAN above a set amount"]],
  apply: ["Take your gold and KYC to the branch, or book a doorstep visit if the lender offers it.", "The lender tests purity and weighs the gold in front of you.", "Read the valuation, rate, repayment type and auction terms in the Key Facts Statement.", "Sign the pledge; the money is paid to your account, often within an hour.", "Repay as agreed; the gold is returned when you close the loan."],
  thingsToKnow: [
    ["Auction", "If you do not repay, the lender can auction the gold after giving you notice. Pay on time or talk to the lender early."],
    ["Return of gold", "RBI rules require the lender to return your gold within a few working days of closure."],
    ["Valuation", "Only the gold content is valued; stones and making charges add nothing."],
    ["Repayment type", "Bullet loans keep EMIs at zero but interest builds up; know the full amount due."],
    ["Renewal", "At the end of the term, you may renew by paying interest, subject to a fresh valuation."],
  ],
  timeline: [["Visit", "At a branch or a doorstep visit."], ["Testing", "Purity and weight are checked in front of you."], ["Valuation", "The loan amount is offered."], ["Agreement", "You sign the pledge and Key Facts Statement."], ["Disbursal", "Often within an hour."]],
  timelineIntro: "Gold loans are among the fastest loans: often the same day.",
  fees: [["Processing fee", "Up to about 1%, or a flat fee, plus GST"], ["Valuation fee", "Some lenders charge for testing the gold"], ["Foreclosure", "Often nil; some schemes have a minimum interest period"], ["Penal charges", "For late payment; a disclosed fixed charge"], ["Auction costs", "If the gold is auctioned, the costs are deducted"]],
  extras: [longSection(null, "If your gold is auctioned", "Auction is the last step, and RBI rules protect you.", [{ kind: "list", items: [
    "The lender must give you notice before auctioning the gold.",
    "Any money left after the loan, interest and costs are recovered must be returned to you.",
    "Keep your contact details current with the lender so you receive every notice.",
  ] }])],
  segments: [
    ["Farmers", ["Banks offer agricultural gold loans at lower rates.", "Use them for crop and farm needs."], null],
    ["Small businesses", ["Quick working capital against gold.", "Compare with a business loan."], "/marketplace/business-loan"],
    ["Low credit score", ["Gold secures the loan, so the score matters less.", "Repaying on time can rebuild your score."], null],
    ["Urgent needs", ["Money within an hour at many lenders.", "Pick a repayment type you can manage."], null],
  ],
  choose: [["Lowest rate", "A bank gold loan"], ["Money within an hour", "A gold loan NBFC or bank with doorstep service"], ["Low monthly outgo", "An interest-only or bullet scheme, knowing the amount due at the end"], ["Flexible borrowing", "A gold overdraft"]],
  improve: [["Bring purchase bills", "They help show ownership and purity."], ["Borrow a lower share", "A lower share of value can bring a better rate."], ["Keep KYC ready", "PAN and Aadhaar speed things up."]],
  faq: [
    ["How much loan can I get per gram of gold?", "The lender values the gold content at a recent average price and lends up to 85% of that value for small loans, falling to 75% for loans above ₹5 lakh."],
    ["Do I need income proof for a gold loan?", "Usually not for smaller loans; some lenders ask for it above a set amount."],
    ["What happens if I cannot repay?", "The lender can auction the gold after notice. Any surplus after the dues must be returned to you."],
    ["Can I get a gold loan with a low credit score?", "Usually yes, as the gold secures the loan."],
    ["Does using the calculators affect my credit score?", "No. They use only the figures you enter."],
  ],
  guides: [
    ["Gold loan EMI calculator", "See the EMI for different amounts and tenures.", calculatorPath("gold-loan-emi"), "%"],
    ["Personal loan", "Compare an unsecured loan.", "/marketplace/personal-loan", "₹"],
    ["Loan against property", "For larger amounts over longer terms.", "/marketplace/loan-against-property", "▤"],
  ],
});

/* ------------------------------------------------------------------------------------------------ Education loan */
export const educationLoanLong = buildLongLoanPage({
  label: "Education Loan", lower: "education loan", crumbs: [["Education Loan", null]], seoTitle: "Education Loan: interest rates, eligibility, documents and tax benefit",
  title: "Plan and apply for an Education Loan in India or abroad",
  copy: "Fund tuition, hostel, books, travel and other study costs, with repayment starting after the course. Estimate the EMI after studies, compare sample offers, and see government schemes and tax benefits.",
  quickCheck: { title: "How much could the co-applicant support?", incomeLabel: "Co-applicant’s monthly income (₹)", incomeWord: "income",
    income: 80000, existing: 10000, years: 10, yearOptions: [5, 7, 10, 12, 15], rate: 10, age: 48, calculator: "education-loan-emi" },
  glance: [["Interest rate", "From about 8% a year", "%"], ["Loan amount", "Course cost, often up to ₹1.5 crore abroad", "₹"], ["Tenure", "Up to 15 years after the course", "▦"]],
  promiseExtra: "the course and institution, the co-applicant",
  offersDepend: "the course, the institution, the co-applicant and any collateral",
  offers: [
    { id: "A", name: "Public sector bank, India, no collateral", rate: 8.75, fee: 0, max: 7.5, days: 10 },
    { id: "B", name: "Public sector bank, abroad, with collateral", rate: 9.5, fee: 0.5, max: 150, days: 15 },
    { id: "C", name: "Private bank, abroad", rate: 10.5, fee: 1, max: 100, days: 10 },
    { id: "D", name: "Education loan NBFC, abroad, no collateral", rate: 11.5, fee: 1, max: 75, days: 7 },
    { id: "E", name: "Public sector bank, top-ranked institution", rate: 8.25, fee: 0, max: 40, days: 10 },
    { id: "F", name: "Private bank, India", rate: 10.75, fee: 1, max: 40, days: 7 },
  ],
  what: [
    "An education loan pays for study in India or abroad: tuition, hostel, books, a laptop, travel and other costs on the institution’s fee schedule. The student is the borrower, usually with a parent or guardian as co-applicant.",
    "Repayment usually starts after a moratorium of the course period plus six months to a year. Interest during the moratorium is simple interest at many banks and may be eligible for a government subsidy, and the interest you pay later can reduce your income tax.",
  ],
  features: [
    ["Loan amount", "Based on the course cost; collateral-free up to ₹7.5 lakh at many banks, and higher with collateral or for top institutions."],
    ["Moratorium", "The course period plus 6 to 12 months before EMIs begin."],
    ["Tenure", "Up to 10 to 15 years after the moratorium."], ["Interest rate", "About 8% to 14% a year; lower at public sector banks."],
    ["Margin", "Nil for small loans; often 5% for study in India and 15% abroad on larger loans."],
    ["Tax benefit", "Interest paid is deductible for up to 8 years under the old tax regime."],
  ],
  emi: { presets: [5, 10, 20, 40, 75], start: { amount: 2000000, rate: 10, months: 120 }, example: { rate: 10, amounts: [500000, 1000000, 2000000, 4000000], years: [7, 10, 15] },
    intro: "Enter the amount, rate and repayment period after the moratorium. Interest that builds up during the course is added to the amount at many lenders." },
  types: [
    ["Education loan for India", "For colleges and universities in India.", null], ["Education loan for abroad", "For study overseas, including travel and living costs.", null],
    ["Collateral-free loan", "Up to a limit, backed by a government credit guarantee.", null], ["Secured education loan", "Higher amounts against property or deposits.", null],
    ["Skill development loan", "For short vocational courses.", null], ["Loan for working professionals", "For executive and part-time programmes.", null],
  ],
  rateIntro: "Education loan rates depend on the institution and collateral as much as on the family’s profile.",
  rateFactors: [["Institution ranking", "Top-ranked institutions get lower rates and collateral-free limits."], ["Collateral", "Property or deposits lower the rate."], ["Co-applicant", "A co-applicant with steady income and a good score helps."], ["Course and country", "Some lenders price by course and destination."], ["Women students", "Some banks offer a small concession."]],
  rateRanges: [
    ["Public sector banks", "About 8% to 11%", "Lower rates; collateral above set limits"], ["Private banks", "About 9.5% to 13%", "Faster processing"],
    ["Education loan NBFCs", "About 10.5% to 14%", "Collateral-free loans for study abroad"],
  ],
  eligibility: [["Nationality", "Indian resident student"], ["Admission", "Confirmed admission to a recognised course and institution"], ["Co-applicant", "A parent, guardian or spouse with income"], ["Academic record", "Lenders may check marks and entrance exam scores"], ["Collateral", "Usually needed above the lender’s collateral-free limit"]],
  amountFactors: [["Course cost", "The institution’s fee schedule, plus allowed living and travel costs."], ["Co-applicant’s income", "Their income and credit score support repayment."], ["Collateral", "Property or deposits raise the amount."], ["Institution", "Top-ranked institutions get higher collateral-free limits."]],
  documents: [
    ["Student", "KYC, mark sheets, entrance exam scores, admission letter and fee schedule; for abroad, passport, visa and test scores"],
    ["Co-applicant", "KYC, salary slips or income tax returns and bank statements"],
    ["Collateral", "Property papers or deposit receipts, if required"],
  ],
  apply: ["Get the admission letter and the institution’s fee schedule.", "Check collateral-free limits and schemes for your institution.", "Compare lenders’ rates, margin and moratorium terms.", "Apply with the student’s and co-applicant’s documents, online or at a branch.", "The lender pays fees directly to the institution, in stages."],
  thingsToKnow: [
    ["Moratorium interest", "Interest during the course adds to what you repay; paying it as you go reduces the total."],
    ["Disbursal", "Fees are paid directly to the institution, semester by semester."],
    ["Insurance", "Some lenders ask for life cover on the student; compare the cost."],
    ["Tax benefit", "Interest paid is deductible for 8 years under the old regime, with no upper limit."],
  ],
  timeline: [["Application", "With admission and fee documents."], ["Assessment", "Course, institution and co-applicant are checked."], ["Collateral check", "If collateral is needed."], ["Sanction", "Sanction letter for visa and admission formalities."], ["Disbursal", "Paid to the institution as fees fall due."]],
  timelineIntro: "Apply early: a sanction letter is often needed for visas and admission deposits.",
  fees: [["Processing fee", "Often nil at public sector banks for smaller loans; up to about 1% elsewhere, plus GST"], ["Collateral charges", "Valuation and legal fees if property is pledged"], ["Prepayment", "Usually nil on floating-rate loans to individuals"], ["Penal charges", "For late EMIs; a disclosed fixed charge"]],
  extras: [longSection(null, "Government support for education loans", "Several central schemes lower the cost or the need for collateral. Check current terms with your bank or the official portals.", [{ kind: "schemeCards", items: [
    { title: "PM-Vidyalaxmi", copy: "For students admitted to top-ranked institutions.", list: ["Collateral-free, guarantor-free loans from banks", "A government credit guarantee on part of the loan", "Interest subvention for families below an income limit"] },
    { title: "Credit guarantee for education loans", copy: "Covers collateral-free bank education loans.", list: ["Guarantees loans up to ₹7.5 lakh", "No collateral or third-party guarantee needed"] },
    { title: "Interest subsidy during moratorium", copy: "For students from lower-income families.", list: ["Covers interest during the course and moratorium", "Family income limits apply"] },
  ] }])],
  extraJump: [],
  segments: [
    ["Study in India", ["Public sector banks offer low rates and collateral-free limits.", "Top-ranked institutions get better terms."], null],
    ["Study abroad", ["Higher amounts, often with collateral.", "NBFCs offer collateral-free options at higher rates."], null],
    ["Women students", ["Some banks offer small rate concessions.", "Compare the full cost."], null],
    ["Working professionals", ["Executive programmes can be funded.", "Your own income supports repayment."], null],
  ],
  choose: [["Lowest rate", "A public sector bank, especially for top-ranked institutions"], ["No collateral, abroad", "An education loan NBFC, at a higher rate"], ["Low cost during the course", "Pay the moratorium interest as you go"], ["A large amount", "A secured loan against property or deposits"]],
  improve: [["Choose a recognised course", "Lenders prefer recognised institutions and courses."], ["Add a strong co-applicant", "Steady income and a good credit score help."], ["Apply early", "Leave time for collateral checks and the sanction letter."], ["Keep documents ready", "Admission letter, fee schedule and mark sheets."]],
  faq: [
    ["How much education loan can I get without collateral?", "Many banks lend up to ₹7.5 lakh without collateral under a government credit guarantee; top-ranked institutions can get more."],
    ["When does repayment start?", "Usually after the course period plus 6 to 12 months."],
    ["Is there a tax benefit on education loans?", "Under the old tax regime, interest paid is deductible for up to 8 years, with no upper limit."],
    ["Who can be the co-applicant?", "Usually a parent or guardian; a spouse or other close relative at some lenders."],
    ["Does using the calculators affect my credit score?", "No. They use only the figures you enter."],
  ],
  guides: [
    ["Education loan EMI calculator", "See the EMI after the course for different amounts.", calculatorPath("education-loan-emi"), "%"],
    ["Personal loan", "For smaller study costs.", "/marketplace/personal-loan", "₹"],
    ["Loan against property", "Fund higher amounts against property.", "/marketplace/loan-against-property", "▤"],
  ],
});

/* ------------------------------------------------------------------------------------------------ Loan against car */
export const loanAgainstCarLong = buildLongLoanPage({
  label: "Loan Against Car", lower: "loan against car", plural: "Loans Against Car", lowerPlural: "loans against car",
  crumbs: [["Loan Against Car", null]], seoTitle: "Loan Against Car: interest rates, eligibility, documents and EMI",
  title: "Get a Loan Against Car you already own",
  copy: "Borrow against your car’s value for any personal or business need, and keep driving it. Check how much your car could support and compare sample offers from banks and NBFCs.",
  quickCheck: { title: "How much could your car support?", incomeLabel: "Monthly income (₹)", incomeWord: "income",
    income: 60000, existing: 5000, years: 3, yearOptions: [1, 2, 3, 4, 5], rate: 14, age: 35, calculator: "term-loan-emi",
    propertyShare: 0.8, propertyLabel: "Current market value of your car (₹, optional)", propertyPlaceholder: "e.g. 500000",
    propertyNote: "a loan of up to 80% of the car’s current value" },
  glance: [["Interest rate", "From about 12% a year", "%"], ["Loan amount", "Up to 50% to 100% of car value", "₹"], ["Tenure", "Up to 5 years", "▦"]],
  promiseExtra: "your income, the car’s age and value",
  offers: [
    { id: "A", name: "Private bank, car owned outright", rate: 13, fee: 1, max: 20, days: 2 }, { id: "B", name: "Private bank, top-up on car loan", rate: 12.5, fee: 1, max: 15, days: 2 },
    { id: "C", name: "NBFC, car refinance", rate: 16, fee: 2, max: 15, days: 1 }, { id: "D", name: "NBFC, commercial vehicle owner", rate: 18, fee: 2, max: 25, days: 2 },
    { id: "E", name: "Small finance bank", rate: 17, fee: 2, max: 10, days: 3 },
  ],
  what: [
    "A loan against car lets you borrow against a car you already own, either outright or with an existing car loan you have repaid regularly. The car is hypothecated to the lender, and you keep using it.",
    "The amount depends on the car’s current market value, its age and your income. It is usually quicker and cheaper than an unsecured personal loan for borrowers with a weaker profile.",
  ],
  features: [
    ["Loan amount", "Usually 50% to 100% of the car’s current value, by lender and car age."], ["Tenure", "1 to 5 years, within the car’s age limit at loan end."],
    ["Interest rate", "About 12% to 20% a year."], ["Security", "The car, by hypothecation on the RC."], ["Use of money", "Any lawful personal or business use."],
  ],
  emi: { presets: [1, 2, 3, 5, 10], start: { amount: 300000, rate: 14, months: 36 }, example: { rate: 14, amounts: [200000, 300000, 500000, 1000000], years: [2, 3, 5] } },
  types: [["Loan on a car you own outright", "Against a car with no existing loan.", null], ["Top-up on an existing car loan", "More money on a car loan with a good record.", null], ["Car loan refinance", "Replace your car loan with a new one, often with extra money.", null], ["Commercial vehicle loan", "For taxis and goods vehicles.", null]],
  rateIntro: "Rates depend on the car, its age and your profile.",
  rateFactors: [["Car age and value", "Newer cars with higher value get better terms."], ["Credit score", "A good score lowers the rate."], ["Income", "Steady income helps."], ["Repayment record", "A good record on an existing car loan helps."]],
  rateRanges: [["Private banks", "About 12% to 16%", "Top-ups for existing customers"], ["NBFCs", "About 14% to 22%", "Flexible on profiles and car age"], ["Small finance banks", "About 15% to 22%", "Smaller towns"]],
  eligibility: [["Ownership", "The car is registered in your name"], ["Car age", "Usually under 10 to 15 years at loan end"], ["Income", "Regular income from salary or business"], ["Credit score", "Usually 650 to 700 or more"]],
  amountFactors: [["Car value", "The lender values the car first."], ["Car age", "Older cars get a lower share."], ["Income", "Your EMI must fit your income."]],
  documents: vehicleDocs(["Car", "RC, insurance, and your existing loan statement if there is one"]),
  apply: ["Check your car’s value and age limit.", "Compare offers, including your current car lender’s top-up.", "Apply with KYC, income proof and the RC.", "The lender values the car and records hypothecation.", "The money is paid to your account."],
  thingsToKnow: [["The car secures the loan", "If you stop paying, the lender can repossess the car."], ["Valuation", "The lender’s valuation decides the amount."], ["Cost", "Compare with a personal loan’s total cost."]],
  timeline: [["Application", "With KYC, income proof and RC."], ["Valuation", "The car is inspected and valued."], ["Sanction", "Often within 1 to 2 days."], ["Hypothecation", "Recorded on the RC."], ["Disbursal", "To your bank account."]],
  fees: [["Processing fee", "Up to about 2%, plus GST"], ["Valuation fee", "For inspecting the car"], ["Foreclosure", "Up to about 3% to 5% on fixed-rate loans"], ["RTO charges", "To record and later remove hypothecation"]],
  segments: [["Salaried", ["Quick top-ups from your car lender.", "Salary slips help."], null], ["Self-employed", ["Use the car to raise working capital.", "Bank statements show income."], "/marketplace/business-loan"], ["Taxi and fleet owners", ["Commercial vehicle loans fund fleets.", "Earnings from the vehicle are assessed."], null]],
  choose: [["Lowest rate", "A top-up from your current car lender"], ["An older car", "An NBFC with higher age limits"], ["No car loan yet", "Compare with a personal loan"]],
  improve: [["Keep the car insured and serviced", "It supports the valuation."], ["Keep a good repayment record", "Especially on your existing car loan."], ["Show income proof", "Steady income helps."]],
  faq: [
    ["How much can I borrow against my car?", "Usually 50% to 100% of its current value, depending on the car’s age and your income."],
    ["Can I get a loan against a car that still has a loan?", "Yes, often as a top-up or refinance, if you have repaid regularly."],
    ["Do I keep using my car?", "Yes. The lender records hypothecation on the RC, and you keep driving the car."],
    ["Does using the calculators affect my credit score?", "No. They use only the figures you enter."],
  ],
  guides: [["Term loan EMI calculator", "See the EMI for different amounts and tenures.", calculatorPath("term-loan-emi"), "%"], ["Car loan", "Finance a new or used car.", loan("car-loan"), "↗"], ["Gold loan", "Another quick secured option.", loan("gold-loan"), "◎"]],
});

/* ------------------------------------------------------------------------------------------------ Micro loan */
export const microLoanLong = buildLongLoanPage({
  label: "Micro Loan", lower: "micro loan", crumbs: [["Micro Loan", null]], seoTitle: "Micro Loan: microfinance rates, eligibility and repayment",
  title: "Micro Loans for small earners and household businesses",
  copy: "Small, collateral-free loans for low-income households, repaid weekly, fortnightly or monthly. Understand the rules that protect you, check what you could repay, and compare sample offers.",
  quickCheck: { title: "How much could you repay comfortably?", incomeLabel: "Monthly household income (₹)", incomeWord: "household income",
    income: 20000, existing: 2000, years: 2, yearOptions: [1, 2, 3], rate: 22, calculator: "personal-loan-emi" },
  glance: [["Interest rate", "About 18% to 26% a year", "%"], ["Loan amount", "₹10,000 to ₹2 lakh, typically", "₹"], ["Tenure", "1 to 3 years", "▦"]],
  promiseExtra: "your household income",
  offersDepend: "your household income and repayment record",
  offers: [
    { id: "A", name: "NBFC-MFI, joint liability group", rate: 23, fee: 1, max: 1, days: 7 }, { id: "B", name: "Small finance bank, group loan", rate: 21, fee: 1, max: 1.5, days: 7 },
    { id: "C", name: "Small finance bank, individual loan", rate: 22, fee: 1.5, max: 3, days: 7 }, { id: "D", name: "Bank, Mudra Shishu loan", rate: 11, fee: 0, max: 0.5, days: 14 },
    { id: "E", name: "NBFC-MFI, repeat borrower", rate: 22, fee: 1, max: 2, days: 5 },
  ],
  what: [
    "A micro loan is a small, collateral-free loan for low-income households, often to run or expand a small business such as a shop, tailoring, dairy or vegetable stall. Many are given to women in groups whose members support each other’s repayment.",
    "RBI rules for microfinance protect borrowers: a household’s annual income must be within a set limit, total loan repayments must stay within half of the household’s monthly income, and there is no prepayment penalty.",
  ],
  features: [
    ["Loan amount", "Usually ₹10,000 to ₹2 lakh, rising with a good repayment record."], ["Tenure", "1 to 3 years."],
    ["Repayment", "Weekly, fortnightly or monthly, as you choose with the lender."], ["Collateral", "None."],
    ["Interest rate", "Set by each lender under its board-approved policy; often 18% to 26% a year."], ["Prepayment", "No penalty for repaying early."],
  ],
  emi: { presets: [0.25, 0.5, 1, 1.5, 2], start: { amount: 50000, rate: 22, months: 24 }, example: { rate: 22, amounts: [25000, 50000, 100000, 200000], years: [1, 2] } },
  types: [["Joint liability group loan", "A small group of borrowers support each other’s repayment.", null], ["Individual micro loan", "For borrowers with a repayment record.", null], ["Mudra Shishu loan", "Up to ₹50,000 for small businesses from banks.", loan("mudra-loan")], ["Self-help group loan", "Loans to women’s self-help groups through banks.", null]],
  rateIntro: "Microfinance rates are set by each lender and must be disclosed clearly.",
  rateFactors: [["Lender type", "Banks and small finance banks can be cheaper than NBFC-MFIs."], ["Repayment record", "Repeat borrowers can get better terms."], ["Loan type", "Group and individual loans are priced differently."]],
  rateRanges: [["NBFC-MFIs", "About 20% to 26%", "Group loans at your doorstep"], ["Small finance banks", "About 18% to 24%", "Group and individual loans"], ["Banks (Mudra, SHG)", "About 9% to 14%", "Scheme loans; more paperwork"]],
  eligibility: [["Household income", "Within the RBI limit for microfinance"], ["Repayment limit", "All loan repayments within 50% of household monthly income"], ["Age", "Usually 18 to 60 years"], ["KYC", "Aadhaar or another valid ID"]],
  amountFactors: [["Household income", "Repayments must stay within half of monthly household income."], ["Existing loans", "Other microfinance loans reduce what you can borrow."], ["Repayment record", "Good repayment raises the next loan."]],
  documents: [["Identity and address", "Aadhaar, voter ID or another valid ID"], ["Household", "Details of household income and other loans"], ["Photos", "Recent photos"]],
  apply: ["Contact a bank, small finance bank or NBFC-MFI branch or field officer.", "Share your household income and existing loans honestly.", "Read the Key Facts Statement: rate, fees and repayment schedule.", "Choose the repayment frequency that suits your income.", "The money is paid to your bank account."],
  thingsToKnow: [["Repayment limit", "Lenders must keep all your loan repayments within half of your household’s monthly income."], ["No prepayment penalty", "You can repay early without a charge."], ["Fair recovery", "Recovery agents must not harass you; complain to the lender and then the RBI Ombudsman."], ["Avoid too many loans", "Borrowing from many lenders can trap you in debt."]],
  timeline: [["Contact", "A branch or field officer."], ["Assessment", "Household income and loans are checked."], ["Group formation", "For group loans."], ["Sanction", "With a Key Facts Statement."], ["Disbursal", "To your bank account."]],
  fees: [["Processing fee", "Up to about 1% to 2%, plus GST"], ["Insurance", "Credit life cover is common; ask about the cost"], ["Prepayment", "Nil"], ["Late payment", "A disclosed charge; ask the lender"]],
  segments: [["Women entrepreneurs", ["Most group loans are for women.", "Self-help group loans through banks."], null], ["Small shops and vendors", ["Working capital for stock.", "Mudra Shishu loans from banks."], loan("mudra-loan")], ["Farm-based businesses", ["Dairy, poultry and goat rearing.", "See farm loan guides."], loan("dairy-farming-loan")]],
  choose: [["Lowest rate", "A bank Mudra or self-help group loan"], ["At your doorstep", "An NBFC-MFI or small finance bank group loan"], ["A larger amount", "An individual loan after a good repayment record"]],
  improve: [["Repay on time", "It raises your next loan and lowers the rate."], ["Share honest income details", "They protect you from over-borrowing."], ["Avoid too many lenders", "One or two loans are easier to manage."]],
  faq: [
    ["Who can get a micro loan?", "Low-income households within RBI’s income limit for microfinance; many lenders focus on women borrowers."],
    ["How much can I repay?", "RBI rules keep all loan repayments within half of your household’s monthly income."],
    ["Can I repay a micro loan early?", "Yes. There is no prepayment penalty on microfinance loans."],
    ["What if a recovery agent harasses me?", "Complain to the lender’s grievance officer, then to the RBI Ombudsman."],
    ["Does using the calculators affect my credit score?", "No. They use only the figures you enter."],
  ],
  guides: [["EMI calculator", "See the instalment for different amounts.", calculatorPath("personal-loan-emi"), "%"], ["Mudra loan", "Collateral-free loans for small businesses.", loan("mudra-loan"), "₹"], ["Business loan", "For growing businesses.", "/marketplace/business-loan", "↗"]],
});
