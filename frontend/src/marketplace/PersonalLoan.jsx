import { useState } from "react";
import EmiCalculator from "./EmiCalculator.jsx";
import { annuityFactor, calculatorPath } from "./calculators.js";
import heroImage from "./personal-loan-hero.webp";
import "./personalLoan.css";

const offers = [
  { id: "A", rate: 10.5, fee: 1, max: 20, days: 2 },
  { id: "B", rate: 12, fee: 0, max: 10, days: 1 },
  { id: "C", rate: 11.25, fee: 1.5, max: 25, days: 3 },
  { id: "D", rate: 13.5, fee: 2, max: 8, days: 1 },
  { id: "E", rate: 14, fee: 1, max: 5, days: 2 },
  { id: "F", rate: 12.75, fee: 0.5, max: 15, days: 4 },
  { id: "G", rate: 10.75, fee: 2, max: 30, days: 5 },
  { id: "H", rate: 15, fee: 0, max: 7, days: 3 },
];

const filters = [
  { key: "days", label: "Processing time", options: [["all", "Any time"], ["1", "Up to 1 day"], ["3", "Up to 3 days"]] },
  { key: "fee", label: "Processing fee", options: [["all", "Any fee"], ["0", "No fee"], ["1", "Up to 1%"]] },
  { key: "sort", label: "Sort by", options: [["default", "Default"], ["rate", "Lowest interest rate"], ["amount", "Highest loan amount"]] },
];
const defaultFilters = { days: "all", fee: "all", sort: "default" };
const sectionLinks = [
  ["pl-emi", "EMI calculator"], ["pl-offers", "Compare offers"], ["pl-rates", "Rates and charges"],
  ["pl-eligibility", "Eligibility"], ["pl-faq", "FAQs"],
];
const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

function OfferList() {
  const [selection, setSelection] = useState(defaultFilters);
  const [expanded, setExpanded] = useState(false);
  const shown = offers.filter(({ days, fee }) =>
    (selection.days === "all" || days <= Number(selection.days)) &&
    (selection.fee === "all" || fee <= Number(selection.fee)));
  if (selection.sort === "rate") shown.sort((first, second) => first.rate - second.rate);
  if (selection.sort === "amount") shown.sort((first, second) => second.max - first.max);

  return <section id="pl-offers" className="pl-section">
    <h2>Compare personal loan examples</h2>
    <p>Illustrative offers for comparing costs. Figures are sample data and do not represent live lender quotes.</p>
    <div className="pl-comparison">
      <aside className="pl-filters" aria-label="Filter sample offers">
        <div className="pl-filter-title"><h3>Filters</h3>
          <button type="button" onClick={() => { setSelection(defaultFilters); setExpanded(false); }}>Clear all</button>
        </div>
        {filters.map(({ key, label, options }) => <fieldset key={key}>
          <legend>{label}</legend>
          {options.map(([value, text]) => <label key={value}>
            <input type="radio" name={key} value={value} checked={selection[key] === value}
              onChange={() => setSelection((previous) => ({ ...previous, [key]: value }))} />{text}
          </label>)}
        </fieldset>)}
      </aside>
      <div>
        <p className="pl-results-count" role="status">{shown.length} sample {shown.length === 1 ? "offer" : "offers"}</p>
        <div className="pl-offer-list">
          {shown.slice(0, expanded ? shown.length : 6).map(({ id, rate, fee, max, days }) => <article className="pl-offer" key={id}>
            <h3><span aria-hidden="true">{id}</span>Sample offer {id}</h3>
            <dl>
              <div><dt>Annual interest</dt><dd>{rate}%</dd></div>
              <div><dt>Processing fee</dt><dd>{fee}%</dd></div>
              <div><dt>Maximum amount</dt><dd>₹{max} lakh</dd></div>
              <div><dt>Processing time</dt><dd>{days} {days === 1 ? "day" : "days"}</dd></div>
            </dl>
            <a href="#pl-next">Application guidance <span aria-hidden="true">→</span></a>
          </article>)}
        </div>
        {shown.length === 0 && <p>Try widening the filters to see more examples.</p>}
        {shown.length > 6 && <button className="pl-outline" type="button" onClick={() => setExpanded(!expanded)}>
          {expanded ? "Show fewer offers" : "Show more offers"}
        </button>}
      </div>
    </div>
  </section>;
}

const faq = [
  ["How does a personal loan work?", "You receive an approved lump sum and repay it in scheduled instalments. For a fixed-rate loan, each instalment generally includes principal and interest."],
  ["How much can I borrow?", "The lender decides based on your income, existing obligations, credit profile, and its lending criteria. Use the EMI calculator to test what fits your budget."],
  ["What should I check besides the interest rate?", "Check the APR, processing charges, total repayment, late fees, and prepayment terms in the lender’s written disclosure."],
  ["Does using the calculator check my credit score?", "The public calculator uses the figures you enter and does not request a credit report."],
  ["Can I repay a personal loan early?", "Check whether your lender allows part-prepayment or full closure and whether it applies a fee or a minimum repayment period."],
];

const guides = [
  ["Estimate your monthly repayment", "Test different amounts and repayment terms to see how they affect interest.", calculatorPath("personal-loan-emi"), "%"],
  ["Understand your credit report", "Review payment history, balances and recent enquiries before applying.", "/marketplace/credit-score", "◉"],
  ["Estimate your borrowing budget", "Use your income and existing payments to estimate an affordable EMI.", calculatorPath("personal-loan-eligibility"), "✓"],
];

export default function PersonalLoan({ accountHref }) {
  return <div className="pl">
    <section className="pl-hero">
      <div className="mp-wrap pl-hero-grid">
        <div className="pl-hero-copy">
          <h1>Personal loans for what comes next</h1>
          <p>Estimate your monthly EMI, compare example terms, and prepare for your personal loan application.</p>
          <ul aria-label="Personal loan resources">
            <li><span aria-hidden="true">%</span>EMI calculator</li>
            <li><span aria-hidden="true">≡</span>Cost comparison</li>
            <li><span aria-hidden="true">✓</span>Eligibility guide</li>
          </ul>
          <a className="mp-button" href="#pl-offers">Compare loan examples <span aria-hidden="true">→</span></a>
        </div>
        <div className="pl-hero-art"><img src={heroImage} alt="" fetchPriority="high" /></div>
      </div>
    </section>
    <nav className="pl-jump" aria-label="On this page">
      <div className="mp-wrap">{sectionLinks.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}</div>
    </nav>
    <div className="mp-wrap pl-body">
      <nav className="pl-breadcrumb" aria-label="Breadcrumb"><a href="/">Home</a><span> / Personal Loan</span></nav>
      <section id="pl-emi" className="pl-section pl-emi">
        <h2>Calculate your personal loan EMI</h2>
        <EmiCalculator presets />
        <p><a href={calculatorPath("personal-loan-prepayment")}>Compare personal loan prepayment options <span aria-hidden="true">→</span></a></p>
      </section>
      <OfferList />
      <div className="pl-guide-layout">
        <div>
          <section className="pl-section">
            <h2>How a personal loan works</h2>
            <p>A personal loan is usually unsecured and repaid in instalments. Decide how much you need and compare the total cost before choosing a term.</p>
            <h3>How to prepare for an application</h3>
            <ol><li>Estimate the amount and monthly payment you can afford.</li><li>Review your credit report and confirm the lender’s eligibility criteria.</li><li>Gather the requested documents and review the lender’s written terms before accepting.</li></ol>
          </section>
          <section id="pl-rates" className="pl-section">
            <h2>Interest rates and charges</h2>
            <p>Ask for the lender’s Key Facts Statement and check the APR and fee breakdown before accepting an offer.</p>
            <table><thead><tr><th scope="col">Cost</th><th scope="col">What to check</th></tr></thead>
              <tbody>
                <tr><th scope="row">Interest and APR</th><td>Compare the annual rate, APR and total repayment for the same amount and tenure.</td></tr>
                <tr><th scope="row">Processing charges</th><td>Check the fee, applicable taxes and whether it is deducted before disbursal.</td></tr>
                <tr><th scope="row">Prepayment and closure</th><td>Check fees, limits and any minimum repayment period.</td></tr>
                <tr><th scope="row">Late payment</th><td>Review the charges and consequences of missing an instalment.</td></tr>
              </tbody>
            </table>
            <h3>Example EMI on a ₹5 lakh loan</h3>
            <p>Illustration at 10% annual interest, excluding fees.</p>
            <table><thead><tr><th scope="col">Tenure</th><th scope="col">Monthly EMI</th><th scope="col">Total interest</th></tr></thead>
              <tbody>{[24, 36, 48, 60].map((months) => {
                const emi = 500000 / annuityFactor(0.1 / 12, months);
                return <tr key={months}><th scope="row">{months} months</th><td>{rupees.format(emi)}</td><td>{rupees.format(emi * months - 500000)}</td></tr>;
              })}</tbody>
            </table>
          </section>
          <section id="pl-eligibility" className="pl-section">
            <h2>Personal loan eligibility and documents</h2>
            <p>Lenders commonly review income, employment or business history, existing repayments, and credit history. Requirements vary by lender.</p>
            <h3>Documents you may need</h3>
            <ul><li>Identity and address proof requested by the lender</li><li>Recent income proof, such as salary slips or income-tax returns</li><li>Recent bank statements and employment or business information</li></ul>
            <h3>Common uses for a personal loan</h3>
            <ul><li>Medical or other unexpected expenses</li><li>Home improvements or a planned event</li><li>Debt consolidation, after comparing total borrowing costs</li></ul>
          </section>
        </div>
        <aside id="pl-next" className="pl-next">
          <h2>Prepare your next step</h2>
          <p>Use Loan Copilot to work through your borrowing questions and prepare your documents.</p>
          <a className="mp-button" href={accountHref}>Continue to Loan Copilot <span aria-hidden="true">→</span></a>
        </aside>
      </div>
      <section id="pl-faq" className="pl-faq pl-section">
        <h2>Personal loan FAQs</h2>
        {faq.map(([question, answer]) => <details key={question}><summary>{question}</summary><p>{answer}</p></details>)}
      </section>
      <section className="pl-section">
        <h2>Personal loan guides and tools</h2>
        <div className="pl-guides">{guides.map(([title, copy, href, icon]) => <a key={href} href={href}>
          <span aria-hidden="true">{icon}</span><h3>{title}</h3><p>{copy}</p>
        </a>)}</div>
      </section>
    </div>
    <div className="pl-bottom">
      <div className="mp-wrap"><span>Planning a personal loan?</span><a href="#pl-emi">Estimate your EMI <span aria-hidden="true">→</span></a></div>
    </div>
  </div>;
}
