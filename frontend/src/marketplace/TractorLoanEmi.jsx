import { useState } from "react";
import { annuityFactor } from "./calculators.js";
import "./tractorLoanEmi.css";
import { H1 } from "./seoContent.jsx";

const initial = { amount: 1000000, rate: 16.5, years: 5 };
const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });

export default function TractorLoanEmi({ accountHref }) {
  const [values, setValues] = useState(initial);
  const months = values.years * 12;
  const emi = values.amount / annuityFactor(values.rate / 1200, months);
  const total = emi * months;

  function calculate(event) {
    event.preventDefault();
    const inputs = new FormData(event.currentTarget);
    setValues({ amount: Number(inputs.get("amount")), rate: Number(inputs.get("rate")), years: Number(inputs.get("years")) });
  }

  return <section className="mp-wrap tle">
    <nav aria-label="Breadcrumb"><a href="/">Home</a> / <a href="/marketplace/business-loan">Business Loan</a> / Tractor Loan EMI</nav>
    <H1>Tractor Loan EMI Calculator</H1>
    <div className="tle-layout">
      <div>
        <div className="tle-calculator">
          <form className="tle-inputs" onSubmit={calculate}>
            <h2>Calculate your EMI</h2>
            <label>Loan amount (₹)<input name="amount" type="number" min="1" max="1000000000" step="0.01" required defaultValue={initial.amount} /></label>
            <div className="tle-input-row">
              <label>Annual interest (%)<input name="rate" type="number" min="0" max="50" step="any" required defaultValue={initial.rate} /></label>
              <label>Tenure (years)<input name="years" type="number" min="1" max="40" step="1" required defaultValue={initial.years} /></label>
            </div>
            <button className="mp-button tle-calculate" type="submit">Calculate</button>
          </form>
          <section className="tle-results" aria-labelledby="tle-results-heading">
            <h2 id="tle-results-heading">Repayment estimate</h2>
            <dl aria-live="polite">
              {[["Monthly EMI", emi], ["Total repayment", total], ["Principal", values.amount],
                ["Total interest", Math.max(0, total - values.amount)]].map(([label, value]) =>
                <div key={label}><dt>{label}</dt><dd>{currency.format(value)}</dd></div>)}
            </dl>
          </section>
        </div>
        <p>Use the amount financed after your down payment. If implements or other equipment are financed in the same loan, include that amount in the principal.</p>
        <p>The calculator assumes a fixed rate and monthly repayments. If your lender quotes seasonal or other payment intervals, check the repayment schedule in its offer.</p>
      </div>
      <aside className="tle-sidebar">
        <h2>Plan your tractor purchase</h2>
        <p>Compare the amount you need, the down payment, and the repayment terms before choosing equipment financing.</p>
        <a className="mp-button" href={accountHref}>Continue to Loan Copilot <span aria-hidden="true">→</span></a>
        <a href="/marketplace/business-loan">Explore business loan guidance</a>
      </aside>
    </div>
  </section>;
}
