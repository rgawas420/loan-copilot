import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { annuityFactor, calculatorPath } from "./calculators.js";
import "./loanEligibility.css";
import "./loanEmiPage.css";
import "./propertyLoanEmi.css";
import { H1 } from "./seoContent.jsx";

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (value) => rupees.format(value);

export default function CompactLoanEmi({ termLoan = false }) {
  const [initialAmount] = useState(() => {
    const value = new URLSearchParams((typeof window === "undefined" ? "" : window.location.search)).get("amount");
    return /^[1-9][0-9]{0,8}$/.test(value ?? "") ? Number(value) : termLoan ? 500000 : 5000000;
  });
  const [amount, setAmount] = useState(initialAmount);
  const [rate, setRate] = useState(termLoan ? 10 : 9);
  const [years, setYears] = useState(termLoan ? 3 : 15);
  const months = years * 12;
  const emi = amount / annuityFactor(rate / 1200, months);
  const total = emi * months;

  return <section className="lap-emi">
    <div className="lap-emi-title"><H1 className="mp-wrap">{termLoan ? "Term Loan" : "Loan Against Property"} EMI Calculator</H1></div>
    <div className="mp-wrap lap-emi-body">
      <h2>Calculate loan EMI</h2>
      <div className="lap-emi-panel">
        <div className="lap-emi-fields">
          <CalculatorSlider label="Loan amount" value={amount} min={Math.min(initialAmount, 10000)} max={Math.max(initialAmount, 100000000)}
            format={money} onChange={setAmount} editableUnit="₹" />
          <CalculatorSlider label="Annual interest rate" value={rate} min={4} max={26} step={0.1}
            format={(value) => `${value}%`} onChange={setRate} editableUnit="%" />
          <CalculatorSlider label="Loan tenure" value={years} min={1} max={30}
            format={(value) => `${value} ${value === 1 ? "year" : "years"}`} onChange={setYears} editableUnit="years" />
        </div>
        <dl className="lap-emi-results" aria-live="polite">
          <div><dt>Monthly EMI</dt><dd>{money(emi)}</dd></div>
          <div><dt>Interest payable</dt><dd>{money(total - amount)}</dd></div>
          <div><dt>Total repayment</dt><dd>{money(total)}</dd></div>
        </dl>
      </div>
      <p className="lap-emi-note">The estimate uses your chosen rate and assumes fixed monthly instalments. It excludes fees and other lender charges.</p>
      <a href={termLoan ? "/marketplace/loans/term-loan" : calculatorPath("loan-against-property-eligibility")}>
        {termLoan ? "Explore the term loan guide" : "Estimate your loan against property eligibility"} <span aria-hidden="true">→</span>
      </a>
    </div>
  </section>;
}
