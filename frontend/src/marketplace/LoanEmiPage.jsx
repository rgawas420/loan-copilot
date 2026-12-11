import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { annuityFactor, calculatorPath, emiSchedule } from "./calculators.js";
import "./loanEmiPage.css";

const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (amount) => currency.format(amount);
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
};

export default function LoanEmiPage({ accountHref, calculator }) {
  const profile = loanEmiProfiles[calculator];
  const home = calculator === "home-loan-emi";
  const loanName = profile.name;
  const [initialAmount] = useState(() => {
    const value = new URLSearchParams(window.location.search).get("amount");
    return /^[1-9][0-9]{0,8}$/.test(value ?? "") ? Number(value) : profile.amount;
  });
  const [amount, setAmount] = useState(initialAmount);
  const [annualRate, setAnnualRate] = useState(profile.rate);
  const [months, setMonths] = useState(profile.months);
  const [years, setYears] = useState(true);
  const [scheduleOpen, setScheduleOpen] = useState(false);
  const emi = amount / annuityFactor(annualRate / 1200, months);
  const total = emi * months;
  const interest = Math.max(0, total - amount);
  const actionHref = home ? `${calculatorPath("home-loan-eligibility")}?${new URLSearchParams({ amount, rate: annualRate, months })}` : accountHref;
  const period = (value) => {
    if (years && value % 12 === 0) return `${value / 12} ${value === 12 ? "year" : "years"}`;
    if (years && value > 12) return `${Math.floor(value / 12)} yr ${value % 12} mo`;
    return `${value} ${value === 1 ? "month" : "months"}`;
  };

  return <section className="mp-wrap ple">
    <h1>{loanName} EMI Calculator</h1>
    <p>Adjust the amount, interest rate and tenure to estimate your monthly EMI, total interest and repayment amount.</p>
    <div className="ple-layout">
      <section className="ple-controls" aria-labelledby="ple-control-heading">
        <h2 id="ple-control-heading">Calculate your {loanName.toLowerCase()} EMI</h2>
        <div className="ple-field">
          <CalculatorSlider label="Loan amount" value={amount} min={Math.min(initialAmount, profile.minAmount)}
            max={Math.max(initialAmount, profile.maxAmount)} format={money} onChange={setAmount} />
          <div className="ple-options" role="group" aria-label="Loan amount presets">
            {profile.presets.map((lakhs) => <button key={lakhs} type="button" aria-pressed={amount === lakhs * 100000}
              onClick={() => setAmount(lakhs * 100000)}>{lakhs >= 100 ? `₹${lakhs / 100}Cr` : `₹${lakhs}L`}</button>)}
          </div>
        </div>
        <div className="ple-fields">
          <div className="ple-field">
            <CalculatorSlider label="Annual interest rate" value={annualRate} min={profile.minRate} max={profile.maxRate} step={0.1}
              format={(value) => `${value}%`} onChange={setAnnualRate} />
          </div>
          <div className="ple-field">
            <CalculatorSlider label="Loan tenure" value={months} min={12} max={profile.maxMonths} format={period} onChange={setMonths} />
            <div className="ple-options" role="group" aria-label="Tenure display units">
              <button type="button" aria-pressed={!years} onClick={() => setYears(false)}>Months</button>
              <button type="button" aria-pressed={years} onClick={() => setYears(true)}>Years</button>
            </div>
          </div>
        </div>
      </section>
      <section className="ple-summary" aria-labelledby="ple-monthly">
        <div className="ple-result" aria-live="polite">
          <h2 id="ple-monthly">Estimated monthly EMI</h2>
          <strong>{money(emi)}</strong>
          <dl>
            <div><dt>Principal amount</dt><dd>{money(amount)}</dd></div>
            <div><dt>Interest amount</dt><dd>{money(interest)}</dd></div>
            <div><dt>Total repayment</dt><dd>{money(total)}</dd></div>
          </dl>
        </div>
        <a className="mp-button" href={actionHref}>{home ? "Check home loan eligibility" : "Continue to Loan Copilot"} <span aria-hidden="true">→</span></a>
      </section>
    </div>
    <p className="ple-note">Estimate assumes a fixed rate and monthly payments. Fees and other lender charges are excluded.</p>
    <details className="ple-schedule" onToggle={(event) => setScheduleOpen(event.currentTarget.open)}>
      <summary>{scheduleOpen ? "Hide" : "View"} amortisation schedule</summary>
      {scheduleOpen && <div className="ple-table-wrap" tabIndex={0} role="region" aria-label="Monthly repayment schedule">
        <table>
          <thead><tr>{["Month", "Payment", "Principal", "Interest", "Remaining balance"].map((label) =>
            <th key={label} scope="col">{label}</th>)}</tr></thead>
          <tbody>{emiSchedule({ amount, annualRate, months }).map((row) => <tr key={row.month}>
            <th scope="row">{row.month}</th><td>{money(row.payment)}</td><td>{money(row.principal)}</td>
            <td>{money(row.interest)}</td><td>{money(row.balance)}</td>
          </tr>)}</tbody>
        </table>
      </div>}
    </details>
  </section>;
}
