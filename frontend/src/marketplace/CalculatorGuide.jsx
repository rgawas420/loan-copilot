import { annuityFactor, estimateLoanEligibility, estimatePrepayment, loanEligibilityAssumptions } from "./calculators.js";

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (value) => rupees.format(value);

const emiNotes = {
  "emi-calculator": "Use the annual reducing-balance rate and enter the duration in months.",
  "personal-loan-emi": "Compare the quoted EMI alongside processing fees and the total amount repayable.",
  "home-loan-emi": "For a floating-rate loan, test a higher rate to see how the payment could change.",
  "business-loan-emi": "Compare the monthly payment with cash flow in slower months as well as peak months.",
  "gold-loan-emi": "This tool models monthly instalments. If your lender quotes a bullet repayment or interest-only plan, use its schedule for comparison.",
  "two-wheeler-loan-emi": "Enter the amount financed after the down payment, including any charges added to the principal.",
  "loan-against-property-emi": "Use the amount you plan to borrow, rather than the property’s market value.",
  "term-loan-emi": "Use this model for monthly instalments and check the lender’s schedule if payments are quarterly or irregular.",
  "tractor-loan-emi": "Some facilities use a seasonal schedule. Check whether the quoted repayment frequency is monthly before comparing.",
  "mudra-loan-emi": "Use the loan amount, annual rate and tenure quoted by your lender. The tool does not select a scheme or assess eligibility.",
  "car-loan-emi": "Enter the financed balance after any deposit or trade-in. Include insurance or fees only if they are financed.",
  "education-loan-emi": "If interest is added during a study or grace period, use the balance at the start of repayment.",
};

const emiExample = 500000 / annuityFactor(0.1 / 12, 36);
const eligibilityExample = estimateLoanEligibility({ age: 30, desired: 3000000, income: 80000, existingEmi: 10000, annualRate: 8, tenure: 240, propertyValue: 4000000 });
const prepaymentExample = estimatePrepayment({ balance: 500000, payment: 50000, annualRate: 10, months: 36 });
const homePrepaymentExample = estimatePrepayment({ balance: 5000000, payment: 500000, annualRate: 8.5, months: 240 });

const guides = {
  emi: {
    definition: "An EMI calculator estimates the fixed monthly instalment needed to repay a loan over a chosen term.",
    result: "It shows the monthly EMI and the split between principal and total interest across the full term.",
    steps: ["Enter the loan principal.", "Enter the annual interest rate and remaining tenure in months.", "Compare the EMI, total interest, and total repayment before choosing a term."],
    method: "The calculator applies the monthly interest rate to a reducing balance. At zero interest, the principal is divided evenly across the term.",
    example: `A ₹5,00,000 loan at 10% for 36 months has an estimated EMI of ${money(emiExample)} and total interest of ${money(emiExample * 36 - 500000)}.`,
    faq: [
      ["Does a longer tenure lower my EMI?", "Usually, for the same balance and interest rate. It can increase the interest paid over the life of the loan."],
      ["Why might the lender quote a different EMI?", "Fees added to principal, rounding, variable rates or different payment dates can change the schedule."],
    ],
  },
  eligibility: {
    definition: "A home loan eligibility calculator estimates how much of your requested loan the chosen income, debts and repayment term can support.",
    result: "It shows an estimated loan amount, EMI, tenure, interest and total repayment.",
    steps: ["Enter your age, monthly take-home income and existing EMIs.", "Set the requested loan amount, annual rate and tenure.", "If you’ve selected a property, enter its value to include the property cap."],
    method: `This estimate allows ${loanEligibilityAssumptions.debtShare * 100}% of take-home income for total EMIs and limits repayment to age ${loanEligibilityAssumptions.maxAgeAtRepayment}. If you enter a property value, it also caps financing at ${loanEligibilityAssumptions.propertyShare * 100}% of that value.`,
    example: `For a ₹30,00,000 request on a ₹40,00,000 property, ₹80,000 take-home pay and ₹10,000 in existing EMIs, the model estimates ${money(eligibilityExample.principal)} at 8% over 20 years for an applicant aged 30.`,
    limits: "The result is an estimate. The lender can apply different income, credit, age or property rules during verification.",
    faq: [
      ["Can I use it before choosing a property?", "Yes. Leave Property finalised set to No to estimate from income and repayment inputs alone."],
      ["Does viewing my result affect my credit score?", "The calculator does not request a credit report. A lender may do so during a formal application."],
    ],
  },
  prepayment: {
    definition: "A prepayment calculator estimates the effect of making a one-time payment toward a loan’s outstanding principal.",
    result: "It compares keeping the term and lowering the EMI with keeping the EMI and shortening the term.",
    steps: ["Enter the outstanding principal and proposed prepayment.", "Enter the annual rate and the number of months remaining.", "Compare the interest savings, revised EMI and revised payoff time."],
    method: "The estimate subtracts the prepayment immediately. It recalculates EMI over the remaining term or models early payoff at the original EMI.",
    example: `On a ₹5,00,000 balance at 10% with 36 months left, a ₹50,000 prepayment reduces estimated EMI to ${money(prepaymentExample.reducedEmi)} if you keep the term. If you keep the EMI, the estimated remaining term is ${prepaymentExample.months} months.`,
    limits: "The model assumes a fixed rate and regular monthly payments. Compare estimated savings with any prepayment fee quoted by your lender.",
    faq: [
      ["Which option typically saves more interest?", "Keeping the EMI usually pays the balance down sooner. Lowering the EMI may be more helpful when you need monthly cash-flow relief."],
      ["Can I enter the full outstanding balance?", "Yes. The model then shows no further instalments. Ask the lender for the actual closure amount, including any accrued interest or fees."],
    ],
  },
  deposit: {
    definition: "A fixed deposit calculator estimates the value of a lump sum at maturity.",
    result: "It separates your starting deposit from the interest earned.",
    steps: ["Enter the amount you plan to deposit.", "Choose the base annual rate and deposit tenure.", "Choose whether to receive interest at maturity, monthly, or quarterly and compare the estimates."],
    method: "For interest paid at maturity, the calculator compounds interest quarterly. For regular payouts, it estimates simple interest and assumes the interest is withdrawn rather than reinvested.",
    example: `₹1,00,000 deposited for one year at 8% becomes approximately ${money(100000 * 1.02 ** 4)} with quarterly compounding, before taxes.`,
    limits: "The estimate excludes taxes and early-withdrawal charges. Actual payout conventions and senior citizen rate differences vary by provider.",
    faq: [
      ["Why might my bank show a different result?", "The product may use a different compounding or payout schedule, different rounding, or a different rate."],
      ["Is the interest shown after tax?", "No. The displayed maturity amount and interest are before tax."],
    ],
  },
  gst: {
    definition: "A GST calculator adds tax to a price or separates the tax from a total that already includes it.",
    result: "It shows the pre-tax amount, GST amount, and tax-inclusive total.",
    steps: ["Choose GST exclusive for a price before tax or GST inclusive for a final price.", "Enter the amount and the GST rate for the transaction.", "Select Calculate GST to see the breakdown."],
    method: "In exclusive mode, GST is the base amount multiplied by the rate and divided by 100. In inclusive mode, GST is the total multiplied by the rate and divided by 100 plus the rate.",
    example: "At an example rate of 18%, ₹1,000 before GST gives ₹180 in tax and a ₹1,180 total. Starting with ₹1,180 in inclusive mode gives the same breakdown.",
    limits: "This calculator takes the rate you enter. It does not determine the correct classification, tax rate or invoice treatment.",
    faq: [
      ["Can I start with a GST-inclusive amount?", "Yes. Select GST inclusive and enter the full amount shown on the invoice."],
      ["Does the calculator split GST into components?", "It displays the combined tax amount."],
    ],
  },
  sip: sipGuide(false),
  daily: sipGuide(true),
};

function sipGuide(daily) {
  const frequency = daily ? "day" : "month";
  const rate = 0.12 / (daily ? 365 : 12);
  const periods = daily ? 365 : 12;
  const payment = daily ? 100 : 1000;
  return {
    definition: daily ? "The Daily SIP Calculator projects the value of daily contributions at an assumed annual return." :
      "The SIP Calculator projects monthly, yearly or one-time investments and estimates what to contribute for a goal.",
    result: "It compares the projected value with the money you contributed.",
    steps: [daily ? "Enter your daily contribution." : "Choose a frequency and enter your investment amount or target.",
      "Enter an annual return assumption and the number of years.", daily ? "Compare projected values across different rates." : "Compare a fixed contribution with one that increases each year."],
    method: daily ? "Contributions are made at day end and compound at a constant daily rate. The model uses 365 days per year." :
      "Recurring payments are made at the end of each period. Step-up increases start each new investment year. A one-time investment begins at the start of the term. Goal mode uses the same model to estimate the starting contribution.",
    example: `${money(payment)} per ${frequency} for a year at an assumed 12% annual return projects to about ${money(payment * Math.expm1(periods * Math.log1p(rate)) / rate)} on contributions of ${money(payment * periods)}.`,
    limits: "Actual returns fluctuate. Fees, taxes and missed contributions can change the outcome.",
    faq: [
      ["Is the projected return guaranteed?", "No. The calculator assumes a constant rate so you can compare scenarios."],
      ["What happens if I enter a 0% return?", "The projection equals the total contributions."],
    ],
  };
}

export default function CalculatorGuide({ calculator }) {
  const { name, slug, type } = calculator;
  const guide = guides[type];
  return <div className="mp-wrap hle-guide-wrap">
    <article className="hle-guide" aria-label={`${name} guide`}>
      <section><h2>What is the {name}?</h2><p>{guide.definition}</p></section>
      <section><h2>What does the calculator show?</h2><p>{guide.result}</p></section>
      <section><h2>How to use the {name}</h2><ol>{guide.steps.map((step) => <li key={step}>{step}</li>)}</ol></section>
      <section><h2>How is the result calculated?</h2><p>{guide.method}</p></section>
      <section><h2>Worked example</h2><p>{slug === "home-loan-prepayment" ?
        `With ₹50,00,000 outstanding at 8.5% and 240 months left, a ₹5,00,000 prepayment reduces the estimated EMI to ${money(homePrepaymentExample.reducedEmi)} if you keep the term. If you keep the EMI, the model estimates ${homePrepaymentExample.months} months remaining.` : guide.example}</p></section>
      <section><h2>What to check when comparing results</h2><p>{guide.limits ?? emiNotes[slug]}</p></section>
      <section className="hle-guide-faq"><h2>FAQs</h2>
        {guide.faq.map(([question, answer]) => <details key={question}><summary>{question}</summary><p>{answer}</p></details>)}
      </section>
    </article>
  </div>;
}
