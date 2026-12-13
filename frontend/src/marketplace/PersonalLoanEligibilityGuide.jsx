import { annuityFactor, calculatorPath, estimateLoanEligibility, loanEligibilityAssumptions } from "./calculators.js";
import { articlePath, articles } from "./articles.js";
import { personalEligibility as c } from "./personalEligibilityContent.js";
import { PointCards, Table, Terms } from "./LongLoanParts.jsx";
import "./personalEligibilityGuide.css";
import { Editable, FaqItems } from "./seoContent.jsx";

// The guide under the Personal Loan Eligibility Calculator: a main column and a sticky sidebar, laid out like the
// long loan pages (.pl tables, FAQ and check-mark lists). Words come from personalEligibilityContent.js; the salary
// and loan-amount tables are computed from the calculator's own model, so they always agree with it.

const { debtShare, maxAgeAtRepayment } = loanEligibilityAssumptions;
const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const lakh = (value) => `₹${+(value / 100000).toFixed(1)} lakh`;
const { rate, months, age } = c.table;

const helps = [
  ["⚖", "Compare sample offers", "See rates, fees and amounts side by side."],
  ["✓", "No credit check", "The calculator never touches your credit score."],
  ["☺", "Guided by Loan Copilot", "Know your chances and the documents to keep ready."],
  ["⌂", "Free calculators", "EMI, eligibility and prepayment tools."],
];
const otherCalculators = [
  ["Home loan eligibility", calculatorPath("home-loan-eligibility")],
  ["Business loan eligibility", calculatorPath("business-loan-eligibility")],
  ["Loan against property eligibility", calculatorPath("loan-against-property-eligibility")],
  ["Personal loan EMI calculator", calculatorPath("personal-loan-emi")],
  ["Personal loan prepayment calculator", calculatorPath("personal-loan-prepayment")],
];

export default function PersonalLoanEligibilityGuide({ example }) {
  const sample = estimateLoanEligibility(example);
  const salaryRows = c.salaries.map((salary) => [rupees.format(salary),
    lakh(estimateLoanEligibility({ age, desired: 1e10, income: salary, existingEmi: 0, annualRate: rate, tenure: months }).principal)]);
  const incomeFor = (amount) => Math.ceil(amount / annuityFactor(rate / 1200, months) / debtShare / 1000) * 1000;
  const reading = c.articles.map((slug) => articles.find((article) => article.slug === slug)).filter(Boolean);

  return <div className="pl peg">
    <div className="peg-layout">
      <article className="peg-main" aria-label="Personal loan eligibility guide">
        <Editable block="what-is-a-personal-loan-eligibility-calculator" label="What is a Personal Loan Eligibility Calculator?" className="pl-section">
          <h2>What is a Personal Loan Eligibility Calculator?</h2>
          <p>A personal loan eligibility calculator is a free online tool that estimates how much you could borrow from your age, income, existing EMIs, the interest rate and the tenure. It helps you pick an amount a lender is likely to approve before you apply.</p>
          <p>Features of the 9paisa personal loan eligibility calculator:</p>
          <ul>{c.features.map((item) => <li key={item}>{item}</li>)}</ul>
          <p className="blp-note">The results are estimates. Lenders apply their own policies and verify your documents before deciding.</p>
        </Editable>

        <Editable block="what-is-personal-loan-eligibility" label="What is Personal Loan Eligibility?" className="pl-section">
          <h2>What is Personal Loan Eligibility?</h2>
          <p>{c.meaning}</p>
        </Editable>

        <Editable block="how-to-calculate-personal-loan-eligibility" label="How to Calculate Personal Loan Eligibility?" className="pl-section">
          <h2>How to Calculate Personal Loan Eligibility?</h2>
          <p>Use the calculator at the top of this page:</p>
          <ol>{c.steps.map((step) => <li key={step}>{step}</li>)}</ol>
          <p>The calculator shows:</p>
          <ul>{c.results.map((item) => <li key={item}>{item}</li>)}</ul>
        </Editable>

        <section className="pl-section">
          <h2>How the Personal Loan Eligibility Calculator Works</h2>
          <Terms items={c.works} />
          <p className="blp-note">For example, a take-home income of {rupees.format(example.income)} with existing EMIs of {rupees.format(example.existingEmi)} leaves {rupees.format(example.income * debtShare - example.existingEmi)} a month for a new EMI. A {rupees.format(example.desired)} loan at {example.annualRate}% over {example.tenure} months needs an EMI of about {rupees.format(sample.emi)}.</p>
        </section>

        <section className="pl-section">
          <h2>How is Personal Loan Eligibility Calculated?</h2>
          <p>Lenders, and this calculator, weigh these factors:</p>
          <Terms items={c.factors} />
          <p className="blp-note">This calculator allows {debtShare * 100}% of take-home income for all EMIs and ends the loan by age {maxAgeAtRepayment}.</p>
        </section>

        <Editable block="personal-loan-eligibility-criteria" label="Personal Loan Eligibility Criteria" className="pl-section">
          <h2>Personal Loan Eligibility Criteria</h2>
          <p>The general criteria most lenders apply:</p>
          <Table caption="Personal loan eligibility criteria" head={["Criteria", "Requirement"]} rows={c.criteria} />
        </Editable>

        <section className="pl-section">
          <h2>Personal Loan Eligibility Based on Salary</h2>
          <p>The maximum amount for each monthly take-home salary, from this calculator’s model.</p>
          <Table caption="Personal loan eligibility by salary" head={["Monthly take-home salary", "Maximum loan amount"]} rows={salaryRows} />
          <p className="blp-note">Assumes no existing EMIs, {rate}% a year over {months / 12} years, and {debtShare * 100}% of income for EMIs. Lenders set their own limits.</p>
        </section>

        <Editable block="personal-loan-eligibility-for-salaried-and-self-employed-individuals" label="Personal Loan Eligibility for Salaried and Self-employed Individuals" className="pl-section">
          <h2>Personal Loan Eligibility for Salaried and Self-employed Individuals</h2>
          <Table caption="Salaried and self-employed eligibility" head={["Eligibility factor", "Salaried", "Self-employed"]} rows={c.salariedVsSelf} />
        </Editable>

        <Editable block="documents-required-to-check-personal-loan-eligibility" label="Documents Required to Check Personal Loan Eligibility" className="pl-section">
          <h2>Documents Required to Check Personal Loan Eligibility</h2>
          <p>The calculator needs no documents. When you apply, lenders usually ask for:</p>
          <Table caption="Documents required" head={["Document", "Purpose"]} rows={c.documents} />
        </Editable>

        <Editable block="personal-loan-eligibility-by-type-of-lender" label="Personal Loan Eligibility by Type of Lender" className="pl-section">
          <h2>Personal Loan Eligibility by Type of Lender</h2>
          <p>How requirements usually differ between kinds of lenders. Check each lender’s own criteria before applying.</p>
          <Table caption="Eligibility by type of lender" head={["Lender type", "Minimum income", "Who they lend to", "Notes"]} rows={c.lenderTypes} />
        </Editable>

        <section className="pl-section">
          <h2>Personal Loan Eligibility vs Loan Approval</h2>
          <p>Being eligible does not guarantee approval. The final decision comes after the lender verifies your application.</p>
          <PointCards items={c.vsApproval.map(([title, points]) => [title, points, null])} />
        </section>

        <Editable block="how-to-improve-personal-loan-eligibility" label="How to Improve Personal Loan Eligibility" className="pl-section">
          <h2>How to Improve Personal Loan Eligibility</h2>
          <Terms items={c.improve} />
        </Editable>

        <Editable block="common-reasons-for-personal-loan-rejection" label="Common Reasons for Personal Loan Rejection" className="pl-section">
          <h2>Common Reasons for Personal Loan Rejection</h2>
          <Terms items={c.rejection} />
        </Editable>

        <section className="pl-section">
          <h2>Check Personal Loan Eligibility by Loan Amount</h2>
          <p>The take-home income each amount needs, with no other EMIs, at {rate}% over {months / 12} years.</p>
          <ul className="peg-amounts">{c.amounts.map((amount) => <li key={amount}>
            <strong>{lakh(amount)} personal loan</strong><span>Needs about {rupees.format(incomeFor(amount))} a month</span>
          </li>)}</ul>
        </section>

        <section className="pl-faq pl-section">
          <h2>FAQs</h2>
          <FaqItems items={c.faq} />
        </section>

        {reading.length > 0 && <section className="pl-section">
          <h2>Personal Loan Guides</h2>
          <div className="pl-guides">{reading.map((article) => <a key={article.slug} href={articlePath(article.slug)}>
            <span aria-hidden="true">✎</span><h3>{article.title}</h3><p>{article.summary}</p>
          </a>)}</div>
        </section>}
      </article>

      <aside className="peg-side" aria-label="More on personal loans">
        <section className="peg-card">
          <h2>Why plan with 9paisa?</h2>
          <ul className="peg-helps">{helps.map(([icon, title, text]) => <li key={title}><span aria-hidden="true">{icon}</span><div><strong>{title}</strong><p>{text}</p></div></li>)}</ul>
        </section>
        <section className="peg-card peg-cta">
          <h2>Find a personal loan for your needs</h2>
          <ul><li>Compare sample rates and fees</li><li>Check the documents you need</li></ul>
          <a className="mp-button" href="/marketplace/personal-loan">Explore personal loans <span aria-hidden="true">→</span></a>
        </section>
        <section className="peg-card">
          <h2>Check eligibility with lenders</h2>
          <p>Each lender’s own eligibility page:</p>
          <ul className="peg-links">{c.banks.map(([name, href]) => <li key={name}><a href={href} target="_blank" rel="noopener noreferrer">{name} personal loan eligibility <span aria-hidden="true">↗</span></a></li>)}</ul>
        </section>
        <section className="peg-card">
          <h2>Other calculators</h2>
          <ul className="peg-links">{otherCalculators.map(([name, href]) => <li key={href}><a href={href}>{name} <span aria-hidden="true">→</span></a></li>)}</ul>
        </section>
      </aside>
    </div>
  </div>;
}
