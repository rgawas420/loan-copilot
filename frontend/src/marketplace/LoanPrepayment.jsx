import { useState } from "react";
import { calculatorPath, estimatePrepayment } from "./calculators.js";
import illustration from "./loan-copilot-feature.webp";
import "./businessLoan.css";
import "./loanPrepayment.css";
import { H1, Intro } from "./seoContent.jsx";

const fields = [
  { key: "balance", label: "Outstanding balance (₹)", initial: "5000000", min: 1, max: 1000000000, step: "any" },
  { key: "payment", label: "One-time prepayment (₹)", initial: "500000", min: 0, max: 1000000000, step: "any" },
  { key: "annualRate", label: "Annual interest rate (%)", initial: "8.5", min: 0, max: 50, step: "any" },
  { key: "months", label: "Remaining tenure (months)", initial: "240", min: 1, max: 480, step: "1" },
];
const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

const personalDefaults = { balance: "500000", payment: "50000", annualRate: "12", months: "36" };

export default function LoanPrepayment({ accountHref, personal }) {
  const loanName = personal ? "Personal Loan" : "Home Loan";
  const loanHref = personal ? "/marketplace/personal-loan" : "/marketplace/home-loan";
  const [inputs, setInputs] = useState(() => Object.fromEntries(fields.map(({ key, initial }) =>
    [key, personal ? personalDefaults[key] : initial])));
  const values = Object.fromEntries(fields.map(({ key }) => [key, Number(inputs[key])]));
  const valid = ({ key, min, max, step }) => inputs[key] !== "" && values[key] >= min &&
    values[key] <= max && (step !== "1" || Number.isInteger(values[key]));
  const invalidPayment = values.payment > values.balance;
  const result = fields.every(valid) && !invalidPayment ? estimatePrepayment(values) : null;

  return <div className={personal ? "bl hlp hlp-personal" : "bl hlp"}>
    <section className="bl-hero">
      <div className="mp-wrap bl-hero-grid">
        <div className="bl-intro">
          <nav aria-label="Breadcrumb"><a href="/">Home</a> / <a href={loanHref}>{loanName}</a> / Prepayment Calculator</nav>
          <H1>{loanName} Prepayment Calculator</H1>
          <Intro>See how a one-time payment toward your outstanding {loanName.toLowerCase()} could lower your monthly EMI or help you pay off the loan sooner.</Intro>
          <div className="bl-benefits">
            <ul>
              <li><span aria-hidden="true">₹</span><div><strong>Estimate interest savings</strong><p>Compare the interest you could avoid in each scenario.</p></div></li>
              <li><span aria-hidden="true">↓</span><div><strong>Reduce your monthly EMI</strong><p>Keep the remaining term and lower your monthly payment.</p></div></li>
              <li><span aria-hidden="true">↘</span><div><strong>Shorten your loan term</strong><p>Keep paying your current EMI and estimate an earlier payoff.</p></div></li>
            </ul>
            <img src={illustration} alt="" decoding="async" />
          </div>
          <nav className="bl-hero-links" aria-label={`${loanName} resources`}>
            <a href="#hlp-results">View comparison</a>
            <a href={loanHref}>{loanName} guide</a>
            {personal && <a href={calculatorPath("personal-loan-eligibility")}>Check loan eligibility</a>}
          </nav>
        </div>
        <section className="hlp-panel" aria-labelledby="hlp-details">
          <h2 id="hlp-details">{personal ? "Personal loan prepayment planner" : "Enter your loan details"}</h2>
          <div className="hlp-panel-body">
            {personal && <div className="hlp-preview" aria-live="polite">
              <span>Estimated EMI before prepayment</span>
              <strong>{result ? currency.format(result.existingEmi) : "—"}</strong>
            </div>}
            <p>Use the remaining principal and tenure from your latest loan statement.</p>
            <div className="mp-fields">
              {fields.map(({ key, label, min, max, step, initial }) => <label key={key}>{label}
                <input type="number" min={min} max={max} step={step} placeholder={personal ? personalDefaults[key] : initial} value={inputs[key]}
                  aria-invalid={!valid({ key, min, max, step }) || (key === "payment" && invalidPayment)}
                  onChange={(event) => setInputs({ ...inputs, [key]: event.target.value })} />
              </label>)}
            </div>
            <a className="mp-button" href="#hlp-results">Compare prepayment options <span aria-hidden="true">→</span></a>
          </div>
        </section>
      </div>
    </section>
    <section className="mp-wrap hlp-results" id="hlp-results">
      <h2>Compare your prepayment options</h2>
      <div aria-live="polite">
        {result ? <>
          <p>Estimated current EMI before prepayment <strong>{currency.format(result.existingEmi)}</strong></p>
          <div className="hlp-result-grid">
            <article>
              <h3>Reduce your EMI</h3>
              <dl><div><dt>New monthly EMI</dt><dd>{currency.format(result.reducedEmi)}</dd></div>
                <div><dt>Interest saved</dt><dd>{currency.format(result.emiInterestSaved)}</dd></div></dl>
            </article>
            <article>
              <h3>Reduce your tenure</h3>
              <dl><div><dt>New remaining term</dt><dd>{result.months} months</dd></div>
                <div><dt>Months saved</dt><dd>{values.months - result.months}</dd></div>
                <div><dt>Interest saved</dt><dd>{currency.format(result.tenureInterestSaved)}</dd></div></dl>
            </article>
          </div>
        </> : <p className="hlp-error">{invalidPayment ? "Enter a prepayment no larger than the outstanding balance." : "Enter valid values in all four fields. The remaining term must be 1–480 whole months."}</p>}
      </div>
      <p>The estimate assumes an immediate prepayment, a fixed interest rate, and monthly repayments. It excludes any lender fees.</p>
      <a className="mp-button" href={accountHref}>Continue to Loan Copilot <span aria-hidden="true">→</span></a>
    </section>
  </div>;
}
