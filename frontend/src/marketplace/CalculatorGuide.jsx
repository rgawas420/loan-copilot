import { annuityFactor, estimateCardRewards, estimateLoanEligibility, estimateMutualFund, estimateNps, estimatePrepayment,
  estimateRecurringDeposit, loanEligibilityAssumptions } from "./calculators.js";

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
const mfExample = estimateMutualFund({ amount: 10000, annualRate: 12, years: 15, expenseRatio: 1, sip: true });
const rdExample = estimateRecurringDeposit({ monthly: 5000, annualRate: 7, months: 36 });
const npsExample = estimateNps({ monthly: 5000, age: 30, annualRate: 10, stepUp: 5, annuityShare: 40, annuityRate: 6 });
const rewardsExample = estimateCardRewards({ categories: [{ spend: 15000, rate: 1 }, { spend: 8000, rate: 2 }, { spend: 5000, rate: 4 }], pointValue: 0.25, annualFee: 500 });
const businessExample = estimateLoanEligibility({ age: 35, desired: 1500000, income: 120000, existingEmi: 15000, annualRate: 16, tenure: 48 });
const lapExample = estimateLoanEligibility({ age: 40, desired: 4000000, income: 150000, existingEmi: 20000, annualRate: 10.5, tenure: 120, propertyValue: 8000000, propertyShare: 0.6 });
const count = new Intl.NumberFormat("en-IN");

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
  "post-office-fd": {
    definition: "This calculator estimates interest and total receipts for a Post Office Time Deposit.",
    result: "It separates the principal returned at maturity from annual interest payouts.",
    steps: ["Enter the amount you plan to deposit.", "Choose a 1-, 2-, 3-, or 5-year term.", "Enter the annual rate published for that term."],
    method: "Interest compounds quarterly within each year and is paid out annually. The calculator assumes each payout is withdrawn.",
    example: "At an illustrative 8%, a ₹1,00,000 deposit produces roughly ₹8,243 in interest per year, before taxes.",
    limits: "The estimate assumes you hold for the full term and excludes taxes. Check the published rates and account rules before opening a deposit.",
    faq: [
      ["Is the example rate a current India Post rate?", "Use the published rate for your term. The rate in the example is illustrative."],
      ["Does the total include the original deposit?", "Yes. Total receipts combine the principal returned at maturity and the interest paid during the term."],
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
  "mutual-fund": {
    definition: "A mutual fund calculator projects a monthly SIP or a lump sum at an assumed return and shows how the scheme's expense ratio reduces the final value.",
    result: "It shows the amount invested, the value after costs, and the value you would have at the full return with no expense ratio.",
    steps: ["Choose Monthly SIP or Lump sum and enter the amount.", "Set the investment period and the expected annual return.", "Enter the scheme's total expense ratio from its factsheet and compare the two values."],
    method: "The calculator runs the same projection twice: once at the return you enter and once at that return minus the expense ratio. The gap between the two is the estimated cost of the expense ratio.",
    example: `₹10,000 a month for 15 years at 12% projects to about ${money(mfExample.grossValue)}. With a 1% expense ratio it projects to about ${money(mfExample.netValue)}, a difference of ${money(mfExample.cost)}.`,
    limits: "Returns change from year to year and are not guaranteed. Exit loads, taxes and the fund's actual performance are not included.",
    faq: [
      ["Where do I find a fund's expense ratio?", "It is published in the scheme's factsheet and on the fund house's website. Direct plans usually have a lower expense ratio than regular plans of the same scheme."],
      ["How is this different from the SIP calculator?", "The SIP calculator focuses on contribution step-ups and goals. This one shows the effect of fund costs on the same investment."],
    ],
  },
  recurring: {
    definition: "A recurring deposit calculator estimates the maturity value of a fixed amount saved every month at a bank or post office.",
    result: "It shows the total deposited, the estimated interest and the maturity value.",
    steps: ["Enter the monthly deposit.", "Enter the annual interest rate offered for your tenure.", "Choose the tenure in months and compare the maturity value."],
    method: "Each monthly deposit earns interest compounded every quarter for the months it remains invested. The first deposit earns for the full tenure and the last for one month.",
    example: `₹5,000 a month for 36 months at 7% gives an estimated maturity value of ${money(rdExample.maturity)}, including about ${money(rdExample.interest)} of interest.`,
    limits: "Providers may round differently or credit interest on other schedules. Tax on interest and penalties for missed instalments are not included.",
    faq: [
      ["What happens if I miss an instalment?", "Many banks charge a penalty for a missed instalment and may close the deposit after several missed months. Check your bank's terms."],
      ["Is RD interest taxable?", "Yes. Interest is added to your income for tax, and banks may deduct TDS above the threshold."],
    ],
  },
  nps: {
    definition: "An NPS calculator estimates the National Pension System corpus at age 60 and splits it into a lump sum and an annuity that pays a monthly pension.",
    result: "It shows the total contributed, the corpus at 60, the lump sum, the annuity amount and an estimated monthly pension.",
    steps: ["Enter your monthly contribution and current age.", "Set the expected return and any yearly increase in contributions.", "Choose the share of the corpus used for an annuity and an annuity rate, then compare the pension."],
    method: "Monthly contributions compound at a constant return until age 60. The annuity share of the corpus is multiplied by the annuity rate and divided by 12 to estimate the monthly pension.",
    example: `₹5,000 a month from age 30, rising 5% a year at a 10% return, builds an estimated corpus of ${money(npsExample.corpus)}. Using 40% for an annuity at 6% gives a pension of about ${money(npsExample.pension)} a month.`,
    limits: "Withdrawal and annuity rules are set by PFRDA and can change. Actual returns depend on your scheme choices and markets, and annuity rates vary by provider.",
    faq: [
      ["Can I withdraw the whole corpus at 60?", "Part of the corpus must normally be used to buy an annuity. The minimum share is set by PFRDA rules, so check the current rule for your account type."],
      ["Is the pension taxable?", "Annuity income is taxed as income in the year you receive it."],
    ],
  },
  rewards: {
    definition: "A credit card rewards calculator estimates how much your reward points are worth over a year, after the card's annual fee.",
    result: "It shows the points earned, their rupee value, the annual fee and the net value as a share of your spend.",
    steps: ["Enter your monthly spend in each category.", "Enter the points the card gives per ₹100 in each category.", "Enter what one point is worth when redeemed and the annual fee."],
    method: "Monthly spend in each category is multiplied by 12, divided by 100 and multiplied by that category's earn rate. The points are valued at the rupee value you enter, and the annual fee is subtracted.",
    example: `₹15,000 a month at 1 point, ₹8,000 at 2 points and ₹5,000 at 4 points per ₹100 earns ${count.format(rewardsExample.points)} points a year. At ₹0.25 a point that is worth ${money(rewardsExample.value)}, or ${money(rewardsExample.net)} after a ₹500 fee.`,
    limits: "Cards cap rewards, exclude some categories and value points differently for flights, vouchers or statement credit. Check the card's reward terms.",
    faq: [
      ["Should I pick a card only on rewards?", "Rewards matter only if you pay the full bill each month. Interest on a carried balance costs far more than the points are worth."],
      ["Why is my point value different?", "The same points can be worth more on one redemption, such as air miles, than on another, such as vouchers. Use the value of the option you will actually use."],
    ],
  },
  "business-loan-eligibility": {
    definition: "A business loan eligibility calculator estimates how much a lender could fund from your monthly business income, existing EMIs and chosen term.",
    result: "It shows an estimated loan amount, EMI, tenure, interest and total repayment.",
    steps: ["Enter your age, monthly business income and existing EMIs.", "Set the loan amount you need, the annual rate and the tenure.", "Compare how a longer tenure or a lower rate changes the amount."],
    method: `The estimate allows ${loanEligibilityAssumptions.debtShare * 100}% of monthly business income for all EMIs, including the new loan, and ends the term by age ${loanEligibilityAssumptions.maxAgeAtRepayment}.`,
    example: `With ₹1,20,000 of monthly business income and ₹15,000 in existing EMIs, a ₹15,00,000 request at 16% over 48 months is estimated at ${money(businessExample.principal)}.`,
    limits: "Lenders assess income from ITRs, bank statements and GST returns, and also check business vintage, turnover and credit history.",
    faq: [
      ["What income should I enter?", "Use the monthly income your business shows in its returns and bank statements after expenses, not sales or turnover."],
      ["Will a lender give exactly this amount?", "No. Treat it as a starting point; the lender decides after reviewing documents and your credit report."],
    ],
  },
  "loan-against-property-eligibility": {
    definition: "A loan against property eligibility calculator estimates how much you can borrow against a property you own.",
    result: "It shows the smaller of what your income can repay and the property value limit, with the EMI, interest and total repayment.",
    steps: ["Enter the market value of the property.", "Enter your age, monthly income and existing EMIs.", "Set the loan amount, rate and tenure, and see which limit applies."],
    method: `The estimate allows ${loanEligibilityAssumptions.debtShare * 100}% of monthly income for all EMIs and caps the loan at 60% of the property's market value.`,
    example: `For an ₹80,00,000 property, ₹1,50,000 monthly income and ₹20,000 existing EMIs, a ₹40,00,000 request at 10.5% over 10 years is estimated at ${money(lapExample.principal)}.`,
    limits: "Lenders value the property themselves and set their own limit by property type, use and title. Residential, commercial and industrial properties are often treated differently.",
    faq: [
      ["Which value does the lender use?", "The lender's own valuation, which can be lower than the price you expect. The loan limit is set on that value."],
      ["Can I use a property that is jointly owned?", "Usually all owners must join the loan as co-borrowers or guarantors. Ask the lender for its rule."],
    ],
  },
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
  const guide = guides[slug] ?? guides[type];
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
