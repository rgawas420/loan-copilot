import { useState } from "react";
import { estimateLoanEligibility, loanEligibilityAssumptions } from "./calculators.js";
import PersonalLoanEligibilityGuide from "./PersonalLoanEligibilityGuide.jsx";
import "./loanEligibility.css";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { H1, Intro } from "./seoContent.jsx";

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (value) => rupees.format(value);
const percent = (value) => `${value}%`;

const homeInitial = { age: 29, desired: 6000000, income: 80000, existingEmi: 10000, annualRate: 7.1, tenure: 240, propertyValue: 7500000 };
const personalInitial = { age: 29, desired: 200000, income: 40000, existingEmi: 10000, annualRate: 10, tenure: 36 };
const homeFields = [
  { key: "age", label: "Age", min: 18, max: 70, format: (value) => `${value} years` },
  { key: "desired", label: "Desired loan amount", min: 100000, max: 100000000, step: 100000, format: money },
  { key: "income", label: "Monthly take-home income", min: 20000, max: 1000000, step: 1000, format: money },
  { key: "existingEmi", label: "Existing monthly EMIs", min: 0, max: 1000000, step: 1000, format: money },
  { key: "annualRate", label: "Annual interest rate", min: 6, max: 25, step: 0.1, format: percent },
];
const personalFields = [
  homeFields[0],
  { ...homeFields[1], min: 50000, max: 5000000, step: 10000 },
  { ...homeFields[4], min: 8, max: 30 },
  { key: "tenure", label: "Loan tenure", min: 12, max: 120 },
  homeFields[2],
  homeFields[3],
];

// Business and LAP reuse the income model; LAP always caps the loan at a share of the property value.
const businessInitial = { age: 35, desired: 1500000, income: 120000, existingEmi: 15000, annualRate: 16, tenure: 48 };
const lapInitial = { age: 40, desired: 4000000, income: 150000, existingEmi: 20000, annualRate: 10.5, tenure: 120, propertyValue: 8000000 };
const lapShare = 0.6;
const businessFields = [
  { ...homeFields[0], min: 21, max: 65 },
  { ...homeFields[1], min: 100000, max: 50000000, step: 50000 },
  { ...homeFields[2], label: "Monthly business income", min: 20000, max: 2000000, step: 5000 },
  homeFields[3],
  { ...homeFields[4], min: 10, max: 30 },
  { key: "tenure", label: "Loan tenure", min: 12, max: 84 },
];
const lapFields = [
  { key: "propertyValue", label: "Market value of the property", min: 1000000, max: 200000000, step: 100000, format: money },
  { ...homeFields[0], min: 21, max: 69 },
  { ...homeFields[1], min: 500000, max: 100000000, step: 100000 },
  homeFields[2],
  homeFields[3],
  { ...homeFields[4], min: 8, max: 20 },
  { key: "tenure", label: "Loan tenure", min: 12, max: 180 },
];
const kinds = {
  business: { name: "Business Loan", href: "/marketplace/business-loan", initial: businessInitial, fields: businessFields,
    intro: "Estimate how much a lender could fund from your monthly business income, existing repayments and chosen term." },
  lap: { name: "Loan Against Property", href: "/marketplace/loan-against-property", initial: lapInitial, fields: lapFields,
    intro: "Estimate a loan against a property you own, limited by both your repayment capacity and the property's value." },
};

function homeValuesFromQuery(search) {
  const params = new URLSearchParams(search);
  const desired = Number(params.get("amount"));
  const annualRate = Number(params.get("rate"));
  const tenure = Number(params.get("months"));
  return {
    ...homeInitial,
    desired: Number.isInteger(desired) && desired >= 1 && desired <= 999999999 ? desired : homeInitial.desired,
    annualRate: annualRate >= 6 && annualRate <= 30 ? annualRate : homeInitial.annualRate,
    tenure: Number.isInteger(tenure) && tenure >= 12 && tenure <= 360 ? tenure : homeInitial.tenure,
  };
}

export default function LoanEligibility({ accountHref, kind = "home" }) {
  const personal = kind === "personal";
  const other = kinds[kind];
  const [initialValues] = useState(() => personal ? personalInitial : other ? other.initial : homeValuesFromQuery((typeof window === "undefined" ? "" : window.location.search)));
  const [values, setValues] = useState(initialValues);
  const [finalised, setFinalised] = useState(false);
  const [years, setYears] = useState(true);
  const lap = kind === "lap";
  const estimate = estimateLoanEligibility({ ...values,
    propertyValue: lap || (kind === "home" && finalised) ? values.propertyValue : null,
    ...(lap ? { propertyShare: lapShare } : {}) });
  const covered = estimate.principal / values.desired * 100;
  const { debtShare, maxAgeAtRepayment, propertyShare } = loanEligibilityAssumptions;
  const loanName = personal ? "Personal Loan" : other ? other.name : "Home Loan";
  const loanHref = personal ? "/marketplace/personal-loan" : other ? other.href : "/marketplace/home-loan";
  const period = (months) => {
    if (!years) return `${months} months`;
    const wholeYears = Math.floor(months / 12);
    const remaining = months % 12;
    if (!remaining) return `${wholeYears} ${wholeYears === 1 ? "year" : "years"}`;
    return wholeYears ? `${wholeYears} yr ${remaining} mo` : `${remaining} mo`;
  };
  const setValue = (key, value) => setValues((current) => ({ ...current, [key]: value }));
  const tenureUnits = <div className="hle-units" role="group" aria-label="Tenure units">
    <button type="button" aria-label="Months" aria-pressed={!years} onClick={() => setYears(false)}>Mo</button>
    <button type="button" aria-label="Years" aria-pressed={years} onClick={() => setYears(true)}>Yr</button>
  </div>;
  const fields = personal ? personalFields : other ? other.fields : [
    ...homeFields.map((field) => field.key === "desired" ? {
      ...field,
      min: Math.min(field.min, initialValues.desired),
      max: Math.max(field.max, initialValues.desired),
      step: initialValues.desired % field.step ? 1 : field.step,
    } : field.key === "annualRate" ? { ...field, max: 30 } : field),
    { key: "tenure", label: "Loan tenure", min: 12, max: 360 },
  ];

  return <section className={personal ? "mp-wrap hle hle-personal" : "mp-wrap hle"}>
    <nav aria-label="Breadcrumb"><a href="/">Home</a> / <a href={loanHref}>{loanName}</a>{personal && " / Personal Loan Eligibility"}</nav>
    <H1>{loanName} Eligibility Calculator{personal && ": Check Eligibility Online"}</H1>
    <Intro>{personal ? "Use the 9paisa personal loan eligibility calculator to estimate how much you could borrow from your age, income, existing EMIs, the interest rate and the tenure. It is free, takes a minute and does not affect your credit score." : other ? other.intro : <>Estimate how much of your desired loan fits your monthly income, existing repayments and chosen term.{!personal && " Add a property value if you have selected a home."}</>}</Intro>

    <div className="hle-panel">
      <section className="hle-controls" aria-labelledby="hle-input-heading">
        <h2 id="hle-input-heading">{personal ? "Check Personal Loan Eligibility Online" : "Your loan details"}</h2>
        {kind === "home" && <fieldset className="hle-property">
          <legend>Property finalised</legend>
          {[true, false].map((value) => <button key={String(value)} type="button" aria-pressed={finalised === value}
            onClick={() => setFinalised(value)}>{value ? "Yes" : "No"}</button>)}
        </fieldset>}
        {kind === "home" && finalised && <CalculatorSlider label="Property value" value={values.propertyValue} min={100000} max={150000000}
          step={100000} format={money} onChange={(value) => setValue("propertyValue", value)} />}
        {fields.map(({ key, format, ...field }) => <CalculatorSlider key={key} {...field} value={values[key]}
          format={key === "tenure" ? period : format} editableUnit={key === "tenure" ? "months" : undefined}
          onChange={(value) => setValue(key, value)}>
          {key === "tenure" && tenureUnits}
        </CalculatorSlider>)}
        {personal && <p className="hle-disclaimer"><strong>Disclaimer:</strong> The results are estimates based on the figures you enter and the assumptions below. They are not a loan offer. Lenders decide after checking your documents and applying their own policies.</p>}
      </section>

      <section className="hle-summary" aria-labelledby="hle-summary-heading">
        <div className="hle-result">
          <div className="hle-chart" style={{ "--hle-covered": `${covered}%` }} aria-hidden="true" />
          <div>
            {personal && <p className="hle-results-label">Results</p>}
            <h2 id="hle-summary-heading">{personal ? "You are eligible for" : "Estimated loan amount"}</h2>
            <output aria-live="polite">{money(estimate.principal)}</output>
            <p>{Math.round(covered)}% of your requested loan</p>
          </div>
        </div>
        <dl className="hle-breakdown">
          <div><dt>Estimated monthly EMI</dt><dd>{money(estimate.emi)}</dd></div>
          {personal && <div><dt>Number of payments</dt><dd>{estimate.principal > 0 ? estimate.months : 0}</dd></div>}
          <div><dt>Tenure used</dt><dd>{estimate.principal > 0 ? period(estimate.months) : "—"}</dd></div>
          {lap && <div><dt>Property value limit ({percent(lapShare * 100)})</dt><dd>{money(values.propertyValue * lapShare)}</dd></div>}
          {!personal && <>
            <div><dt>Estimated interest</dt><dd>{money(estimate.interest)}</dd></div>
            <div><dt>Total repayment</dt><dd>{money(estimate.total)}</dd></div>
          </>}
        </dl>
        <a className="mp-button" href={accountHref}>Continue to Loan Copilot <span aria-hidden="true">→</span></a>
        <p className="hle-assumptions"><strong>Estimate assumptions.</strong> Total monthly EMIs are capped at {percent(debtShare * 100)} of {kind === "business" ? "monthly business income" : "take-home income"}. The term ends by age {maxAgeAtRepayment}.{kind === "home" && ` When a property value is provided, financing is also capped at ${percent(propertyShare * 100)} of that value.`}{lap && ` The loan is also capped at ${percent(lapShare * 100)} of the property's market value; lenders set their own limit after valuation.`} The estimate excludes fees and uses a fixed rate. Lenders apply their own criteria.</p>
      </section>
    </div>
    {personal && <PersonalLoanEligibilityGuide example={personalInitial} />}
  </section>;
}
