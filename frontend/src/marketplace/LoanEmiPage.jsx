import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { annuityFactor, calculatorPath, emiSchedule, loanEmiProfiles } from "./calculators.js";
import "./loanEmiPage.css";
import { H1, Intro } from "./seoContent.jsx";

const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (amount) => currency.format(amount);

export default function LoanEmiPage({ accountHref, calculator }) {
  const profile = loanEmiProfiles[calculator];
  const home = calculator === "home-loan-emi";
  const mudra = calculator === "mudra-loan-emi";
  const editable = true; // every loan EMI calculator has typed boxes next to its sliders
  const loanName = profile.name;
  const [initialAmount] = useState(() => {
    const value = new URLSearchParams((typeof window === "undefined" ? "" : window.location.search)).get("amount");
    if (!/^[1-9][0-9]{0,8}$/.test(value ?? "")) return profile.amount;
    const requested = Number(value);
    return mudra ? Math.min(requested, profile.maxAmount) : requested;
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

  return <section className={editable ? "mp-wrap ple ple-editable" : "mp-wrap ple"}>
    <H1>{loanName} EMI Calculator</H1>
    <Intro>Adjust the amount, interest rate and tenure to estimate your monthly EMI, total interest and repayment amount.</Intro>
    <div className="ple-layout">
      <section className="ple-controls" aria-labelledby="ple-control-heading">
        <h2 id="ple-control-heading">Calculate your {loanName.toLowerCase()} EMI</h2>
        <div className="ple-field">
          <CalculatorSlider label="Loan amount" value={amount} min={Math.min(initialAmount, profile.minAmount)}
            max={Math.max(initialAmount, profile.maxAmount)} format={money} onChange={setAmount}
            editableUnit={editable ? "₹" : undefined} />
          <div className="ple-options" role="group" aria-label="Loan amount presets">
            {profile.presets.map((lakhs) => <button key={lakhs} type="button" aria-pressed={amount === lakhs * 100000}
              onClick={() => setAmount(lakhs * 100000)}>{lakhs >= 100 ? `₹${lakhs / 100}Cr` : lakhs < 1 ? `₹${lakhs * 100}K` : `₹${lakhs}L`}</button>)}
          </div>
        </div>
        <div className="ple-fields">
          <div className="ple-field">
            <CalculatorSlider label="Annual interest rate" value={annualRate} min={profile.minRate} max={profile.maxRate} step={0.1}
              format={(value) => `${value}%`} onChange={setAnnualRate} editableUnit={editable ? "%" : undefined} />
          </div>
          <div className="ple-field">
            <CalculatorSlider label="Loan tenure" value={months} min={12} max={profile.maxMonths} format={period} onChange={setMonths}
              editableUnit={editable ? "months" : undefined} />
            <div className="ple-options" role="group" aria-label="Tenure display units">
              <button type="button" aria-pressed={!years} onClick={() => setYears(false)}>Months</button>
              <button type="button" aria-pressed={years} onClick={() => setYears(true)}>Years</button>
            </div>
          </div>
        </div>
      </section>
      <section className="ple-summary" aria-labelledby="ple-monthly">
        <div className="ple-result" aria-live="polite">
          <div className="ple-emi-heading">
            <h2 id="ple-monthly">Estimated monthly EMI</h2>
            <strong>{money(emi)}</strong>
          </div>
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
    {mudra && <p className="ple-note">The starting terms are illustrative. Amounts above ₹10 lakh fall under Tarun Plus, which requires successful repayment of a previous Tarun loan. <a href="https://www.financialservices.gov.in/node/3467">Check official MUDRA scheme details</a>.</p>}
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
