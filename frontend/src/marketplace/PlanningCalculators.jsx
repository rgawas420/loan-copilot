import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { estimateCardRewards, estimateMutualFund, estimateNps, estimateRecurringDeposit } from "./calculators.js";
import "./loanEligibility.css";
import "./planningCalculators.css";
import { H1, Intro } from "./seoContent.jsx";

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (value) => rupees.format(value);
const percent = (value) => `${value}%`;
const yearsText = (value) => `${value} ${value === 1 ? "year" : "years"}`;

// The shared page: breadcrumb, heading, inputs on the left, result panel on the right.
function CalculatorPage({ title, intro, inputs, headline, value, caption, share, rows, note, children }) {
  return <section className="mp-wrap hle pc">
    <nav aria-label="Breadcrumb"><a href="/">Home</a> / <span>Calculators</span></nav>
    <H1>{title}</H1>
    <Intro>{intro}</Intro>
    <div className="hle-panel">
      <section className="hle-controls" aria-label="Your inputs">
        <h2>Your details</h2>
        {inputs}
      </section>
      <section className="hle-summary" aria-label="Result">
        <div className="hle-result">
          {share !== undefined && <div className="hle-chart" style={{ "--hle-covered": `${Math.max(0, Math.min(100, share))}%` }} aria-hidden="true" />}
          <div>
            <h2>{headline}</h2>
            <output aria-live="polite">{value}</output>
            {caption && <p>{caption}</p>}
          </div>
        </div>
        <dl className="hle-breakdown">
          {rows.map(([label, amount]) => <div key={label}><dt>{label}</dt><dd>{amount}</dd></div>)}
        </dl>
        {children}
        <p className="hle-assumptions"><strong>Estimate assumptions.</strong> {note}</p>
      </section>
    </div>
  </section>;
}

function Toggle({ label, options, value, onChange }) {
  return <fieldset className="hle-property pc-toggle">
    <legend>{label}</legend>
    {options.map(([option, name]) => <button key={String(option)} type="button" aria-pressed={value === option}
      onClick={() => onChange(option)}>{name}</button>)}
  </fieldset>;
}

export function MutualFundCalculator() {
  const [sip, setSip] = useState(true);
  const [amount, setAmount] = useState(10000);
  const [years, setYears] = useState(15);
  const [annualRate, setAnnualRate] = useState(12);
  const [expenseRatio, setExpenseRatio] = useState(1);
  const changeMode = (next) => {
    setSip(next);
    setAmount(next ? 10000 : 500000);
  };
  const result = estimateMutualFund({ amount, annualRate, years, expenseRatio, sip });
  return <CalculatorPage title="Mutual Fund Calculator"
    intro="Project a monthly SIP or a one-time lump sum in a mutual fund, and see how much the scheme's annual expense ratio can take out of the final value."
    inputs={<>
      <Toggle label="How you invest" options={[[true, "Monthly SIP"], [false, "Lump sum"]]} value={sip} onChange={changeMode} />
      <CalculatorSlider label={sip ? "Monthly investment" : "One-time investment"} value={amount}
        min={sip ? 500 : 10000} max={sip ? 200000 : 10000000} step={sip ? 500 : 10000} format={money} onChange={setAmount} />
      <CalculatorSlider label="Investment period" value={years} min={1} max={40} format={yearsText} onChange={setYears} />
      <CalculatorSlider label="Expected annual return" value={annualRate} min={1} max={25} step={0.5} format={percent} onChange={setAnnualRate} />
      <CalculatorSlider label="Expense ratio" value={expenseRatio} min={0} max={2.5} step={0.05} format={percent} onChange={setExpenseRatio} />
    </>}
    headline="Estimated value after costs" value={money(result.netValue)}
    caption={`${money(result.cost)} less than the same return with no expense ratio`}
    share={result.invested / result.netValue * 100}
    rows={[
      ["Total invested", money(result.invested)],
      ["Estimated gains after costs", money(Math.max(0, result.netValue - result.invested))],
      ["Value at the full return", money(result.grossValue)],
      ["Estimated value after costs", money(result.netValue)],
    ]}
    note="The return is constant and the expense ratio is taken from it every year. Exit loads, taxes and market swings are not included. Mutual fund returns are not guaranteed." />;
}

export function RecurringDepositCalculator() {
  const [monthly, setMonthly] = useState(5000);
  const [annualRate, setAnnualRate] = useState(7);
  const [months, setMonths] = useState(36);
  const result = estimateRecurringDeposit({ monthly, annualRate, months });
  return <CalculatorPage title="Recurring Deposit Calculator"
    intro="Estimate the maturity value of a fixed amount saved every month in a recurring deposit."
    inputs={<>
      <CalculatorSlider label="Monthly deposit" value={monthly} min={500} max={200000} step={500} format={money} onChange={setMonthly} />
      <CalculatorSlider label="Annual interest rate" value={annualRate} min={3} max={10} step={0.05} format={percent} onChange={setAnnualRate} />
      <CalculatorSlider label="Deposit tenure" value={months} min={6} max={120} step={3} format={(value) => `${value} months`} onChange={setMonths} />
    </>}
    headline="Estimated maturity value" value={money(result.maturity)}
    caption={`Interest of ${money(result.interest)} on ${months} deposits`}
    share={result.invested / result.maturity * 100}
    rows={[
      ["Total deposited", money(result.invested)],
      ["Estimated interest", money(result.interest)],
      ["Maturity value", money(result.maturity)],
    ]}
    note="Each deposit is made at the start of the month and earns interest compounded every quarter until maturity. Tax on the interest and penalties for missed instalments are not included." />;
}

export function NpsCalculator() {
  const [monthly, setMonthly] = useState(5000);
  const [age, setAge] = useState(30);
  const [annualRate, setAnnualRate] = useState(10);
  const [stepUp, setStepUp] = useState(5);
  const [annuityShare, setAnnuityShare] = useState(40);
  const [annuityRate, setAnnuityRate] = useState(6);
  const result = estimateNps({ monthly, age, annualRate, stepUp, annuityShare, annuityRate });
  return <CalculatorPage title="NPS Calculator"
    intro="Estimate the National Pension System corpus at age 60, how much of it could be taken as a lump sum, and the monthly pension the rest could buy."
    inputs={<>
      <CalculatorSlider label="Monthly contribution" value={monthly} min={500} max={100000} step={500} format={money} onChange={setMonthly} />
      <CalculatorSlider label="Your age" value={age} min={18} max={59} format={(value) => `${value} years`} onChange={setAge} />
      <CalculatorSlider label="Expected annual return" value={annualRate} min={5} max={14} step={0.5} format={percent} onChange={setAnnualRate} />
      <CalculatorSlider label="Yearly contribution increase" value={stepUp} min={0} max={15} format={percent} onChange={setStepUp} />
      <CalculatorSlider label="Share used to buy an annuity" value={annuityShare} min={20} max={100} step={5} format={percent} onChange={setAnnuityShare} />
      <CalculatorSlider label="Expected annuity rate" value={annuityRate} min={4} max={9} step={0.25} format={percent} onChange={setAnnuityRate} />
    </>}
    headline="Estimated monthly pension" value={money(result.pension)}
    caption={`From a corpus of ${money(result.corpus)} at age 60`}
    share={result.annuity / result.corpus * 100}
    rows={[
      ["Total contributed", money(result.invested)],
      ["Corpus at 60", money(result.corpus)],
      ["Lump sum you could withdraw", money(result.lumpSum)],
      ["Amount used for the annuity", money(result.annuity)],
    ]}
    note="Contributions are monthly until age 60 and earn a constant return. The minimum share that must buy an annuity is set by PFRDA rules, which can change; check the current rule before you plan. Taxes and charges are not included." />;
}

const cardCategories = [
  ["Groceries, fuel and bills", 15000, 1],
  ["Online shopping", 8000, 2],
  ["Dining and travel", 5000, 4],
];

export function CardRewardsCalculator() {
  const [categories, setCategories] = useState(cardCategories.map(([name, spend, rate]) => ({ name, spend, rate })));
  const [pointValue, setPointValue] = useState(0.25);
  const [annualFee, setAnnualFee] = useState(500);
  const update = (index, key, value) => setCategories((current) => current.map((item, at) => at === index ? { ...item, [key]: value } : item));
  const result = estimateCardRewards({ categories, pointValue, annualFee });
  const points = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 }).format(result.points);
  return <CalculatorPage title="Credit Card Rewards Calculator"
    intro="Estimate the yearly value of credit card reward points from how much you spend in each category, then compare it with the card's annual fee."
    inputs={<>
      {categories.map(({ name, spend, rate }, index) => <div className="pc-category" key={name}>
        <h3>{name}</h3>
        <CalculatorSlider label={`${name} monthly spend`} value={spend} min={0} max={200000} step={500} format={money} onChange={(value) => update(index, "spend", value)} />
        <CalculatorSlider label={`${name} points per ₹100`} value={rate} min={0} max={10} step={0.5} format={(value) => `${value} ${value === 1 ? "point" : "points"}`} onChange={(value) => update(index, "rate", value)} />
      </div>)}
      <CalculatorSlider label="Value of one point" value={pointValue} min={0.05} max={1} step={0.05} format={(value) => `₹${value.toFixed(2)}`} onChange={setPointValue} />
      <CalculatorSlider label="Annual fee" value={annualFee} min={0} max={10000} step={100} format={money} onChange={setAnnualFee} />
    </>}
    headline="Net yearly reward value" value={money(result.net)}
    caption={`${points} points a year, an effective ${result.effectiveRate.toFixed(2)}% back after the fee`}
    rows={[
      ["Yearly card spend", money(result.spend)],
      ["Points earned in a year", points],
      ["Value of the points", money(result.value)],
      ["Annual fee", money(annualFee)],
      ["Net yearly value", money(result.net)],
    ]}
    note="The earn rates and point value are what you enter: check your card's reward terms, caps and excluded categories. Annual fee waivers and GST on the fee are not included." />;
}
