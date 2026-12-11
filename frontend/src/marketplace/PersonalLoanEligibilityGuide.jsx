import { estimateLoanEligibility, loanEligibilityAssumptions } from "./calculators.js";

const banks = [
  ["ICICI Bank", "Review the separate eligibility and document requirements for salaried and self-employed applicants.", "https://www.icici.bank.in/personal-banking/loans/personal-loan/eligibility"],
  ["Axis Bank", "Check the income evidence and identity documents listed for your application.", "https://cug.axisbank.com/loans/personal-loan/eligibility-documentations"],
  ["State Bank of India", "Review the documents requested for SBI’s Xpress Credit salaried application.", "https://sbi.co.in/documents/16012/74139/10062022_Xpress%2BCredit%2BLoan%2BApplication%2Bammended%2Bon%2B09102018.pdf/59ac11a5-588a-da3c-f320-1e24ff653a22?t=1654862288673#page=1"],
];

const faqs = [
  ["Does using the calculator affect my credit score?", "No. The 9paisa calculator uses the figures you enter and does not request a credit report. A lender may check your credit as part of a formal application."],
  ["Can I calculate eligibility without uploading documents?", "Yes. Enter your age, take-home income, existing monthly payments, desired amount, interest rate and tenure. The lender may ask for documents later to verify your application."],
  ["Why is my estimate lower than the amount I entered?", "Your existing monthly payments may leave too little room for the requested EMI, or the age limit may shorten the term used in the estimate."],
  ["Does a longer tenure improve eligibility?", "For the same income, interest rate and loan amount, a longer tenure generally reduces the monthly EMI. It usually increases total interest, so compare both costs."],
  ["Can I get a personal loan if I’m self-employed?", "Some lenders accept self-employed applicants. Check which income records, business history and financial statements they require."],
  ["Does the calculator guarantee approval?", "No. The lender makes the approval decision after verifying your information and applying its own credit policy."],
];

const { debtShare, maxAgeAtRepayment } = loanEligibilityAssumptions;
const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

export default function PersonalLoanEligibilityGuide({ example }) {
  const estimate = estimateLoanEligibility(example);
  const emiBudget = rupees.format(example.income * debtShare - example.existingEmi);
  return <article className="hle-guide" aria-label="Personal loan eligibility guide">
    <section><h2>What is a Personal Loan Eligibility Calculator?</h2>
      <p>It estimates how much of your requested loan fits your repayment budget. Use it to compare amounts and tenures before starting an application.</p>
    </section>
    <section><h2>What is Personal Loan Eligibility?</h2>
      <p>Personal loan eligibility is how closely your profile meets a lender’s borrowing requirements. Lenders may consider your age, income, work or business history, credit record, and existing debts.</p>
    </section>
    <section><h2>How to Calculate Personal Loan Eligibility</h2>
      <ol><li>Start with your monthly take-home income and add up your existing monthly loan payments.</li><li>Enter your age, requested amount, expected annual interest rate and preferred tenure.</li><li>Check the estimated loan amount and EMI. Try a smaller amount if the payment leaves too little room for your regular expenses.</li></ol>
    </section>
    <section><h2>How the Personal Loan Eligibility Calculator Works</h2>
      <p>The estimate updates as you move the sliders. A higher rate or more existing debt can reduce the amount the same budget supports. The result is capped at the amount you request.</p>
    </section>
    <section><h2>How is Personal Loan Eligibility Calculated?</h2>
      <p>The calculator allocates {debtShare * 100}% of monthly take-home income to all EMIs, then subtracts existing EMIs. It uses the remaining budget, interest rate, and tenure to estimate principal. It shortens the tenure if repayment would otherwise extend past age {maxAgeAtRepayment}.</p>
      <p>For example, take-home income of {rupees.format(example.income)} and existing EMIs of {rupees.format(example.existingEmi)} leave {emiBudget} per month under this model. A {rupees.format(example.desired)} loan at {example.annualRate}% over {example.tenure} months has an estimated EMI of {rupees.format(estimate.emi)}.</p>
    </section>
    <section><h2>Personal Loan Eligibility Criteria</h2>
      <ul><li>Age at application and when the loan ends</li><li>Monthly income and how consistently you receive it</li><li>Employment history or time in business</li><li>Credit history, existing monthly repayments and other obligations</li><li>Identity, address and income records that the lender can verify</li></ul>
    </section>
    <section><h2>Personal Loan Eligibility Based on Salary</h2>
      <p>Use the amount you take home after deductions. Two people with the same salary can qualify for different amounts if their existing payments or credit histories differ. Minimum income requirements depend on the lender and product.</p>
    </section>
    <section><h2>Personal Loan Eligibility for Salaried and Self-employed Individuals</h2>
      <p><strong>Salaried applicants</strong> can prepare payslips and bank statements showing salary credits. Lenders may check employment history and income stability.</p>
      <p><strong>Self-employed applicants</strong> may need to show income tax returns, business bank statements, financial statements, or proof the business is active.</p>
    </section>
    <section><h2>Documents Required to Check Personal Loan Eligibility</h2>
      <p>The online estimate needs no uploads. For a lender’s formal check, prepare the items relevant to your application:</p>
      <ul><li>Identity and address proof accepted by the lender</li><li>Recent bank statements and proof of income</li><li>Payslips or self-employment records, as applicable</li><li>Details of existing loans and recurring repayments</li></ul>
    </section>
    <section><h2>Personal Loan Eligibility for Top Banks</h2>
      <p>Check each bank’s own requirements for the product and applicant category you’re considering.</p>
      <ul>{banks.map(([name, description, href]) => <li key={name}><strong>{name}.</strong> {description} <a href={href}>Official guidance</a></li>)}</ul>
    </section>
    <section><h2>Personal Loan Eligibility vs Loan Approval</h2>
      <p>Eligibility indicates whether the loan could fit stated requirements. Approval is the lender’s decision after it verifies your application, assesses credit risk, and confirms the amount, rate, and other terms it can offer.</p>
    </section>
    <section><h2>How to Improve Personal Loan Eligibility</h2>
      <ul><li>Pay bills and EMIs on time.</li><li>Review your credit report and dispute errors with the bureau or reporting lender.</li><li>Reduce existing debt where practical, and avoid submitting several applications at once.</li><li>Request an amount that fits your income and keep income records current.</li></ul>
    </section>
    <section><h2>Common Reasons for Personal Loan Rejection</h2>
      <ul><li>Income below the lender’s requirement or too much income committed to existing payments</li><li>Missed repayments, high debt, or several recent credit enquiries</li><li>Employment or business history that falls short of the lender’s criteria</li><li>Missing documents or details that do not match across records</li></ul>
      <p>For examples of how a lender describes these factors, see <a href="https://www.icici.bank.in/personal-banking/loans/personal-loan/instant-loan/instant-loan-faqs">ICICI Bank’s eligibility FAQs</a>.</p>
    </section>
    <section className="hle-guide-faq"><h2>FAQs</h2>
      {faqs.map(([question, answer]) => <details key={question}><summary>{question}</summary><p>{answer}</p></details>)}
    </section>
  </article>;
}
