import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { projectInvestment } from "./calculators.js";
import "./sipCalculator.css";
import { H1, Intro } from "./seoContent.jsx";

const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const currency = (value) => money.format(value);
const percent = (value) => `${value}%`;
const frequencies = [
  { value: 12, name: "Monthly SIP", unit: "per month" },
  { value: 1, name: "Yearly SIP", unit: "per year" },
  { value: 0, name: "One-time investment", unit: "one time" },
];

export default function SipCalculator({ daily = false }) {
  const [goalMode, setGoalMode] = useState(false);
  const [frequency, setFrequency] = useState(daily ? 365 : 12);
  const [investment, setInvestment] = useState(daily ? 100 : 10000);
  const [goal, setGoal] = useState(10000000);
  const [years, setYears] = useState(daily ? 11 : 20);
  const [annualRate, setAnnualRate] = useState(daily ? 15 : 12);
  const [stepUp, setStepUp] = useState(10);
  const [withStepUp, setWithStepUp] = useState(true);
  const stepUpAvailable = !daily && frequency > 0;
  const unit = daily ? "per day" : frequencies.find(({ value }) => value === frequency).unit;
  const settings = { annualRate, years, frequency, stepUp: stepUpAvailable && withStepUp ? stepUp : 0 };
  const amount = goalMode ? Math.ceil(goal / projectInvestment({ amount: 1, ...settings }).total) : investment;
  const { invested, total } = projectInvestment({ amount, ...settings });
  const growth = Math.max(0, total - invested);

  return <section className="mp-wrap sip-page">
    <H1>{daily ? "Daily SIP Calculator" : "SIP Calculator"}</H1>
    <Intro>{daily ? "Enter your daily contribution, investment period and expected return to see how your investment could grow." :
      "Project the value of a steady investment or estimate how much to contribute toward a goal."}</Intro>
    <div className="sip-layout">
      <div>
        {!daily && <div className="sip-tabs" role="group" aria-label="Calculation mode">
          <button type="button" aria-pressed={!goalMode} onClick={() => setGoalMode(false)}>I know my investment amount</button>
          <button type="button" aria-pressed={goalMode} onClick={() => setGoalMode(true)}>I know my goal amount</button>
        </div>}
        <div className="sip-controls">
          {daily ? <h2>Calculate daily SIP returns</h2> : <div className="sip-options" role="group" aria-label="Investment frequency">
            {frequencies.map(({ value, name }) => <button key={value} type="button" aria-pressed={frequency === value}
              onClick={() => setFrequency(value)}>{name}</button>)}
          </div>}
          {goalMode ? <CalculatorSlider label="Goal amount" value={goal} min={50000} max={100000000} step={50000} format={currency} onChange={setGoal} /> :
            <CalculatorSlider label={daily ? "Daily contribution" : "Investment amount"} value={investment}
              min={daily ? 10 : 100} max={daily ? 10000 : 1000000} step={daily ? 10 : 100}
              format={(value) => `${currency(value)} ${unit}`} onChange={setInvestment} />}
          <CalculatorSlider label="Investment period" value={years} min={1} max={daily ? 25 : 40} format={(value) => `${value} ${value === 1 ? "year" : "years"}`} onChange={setYears} />
          <CalculatorSlider label="Expected annual return" value={annualRate} min={0} max={30} step={0.1} format={percent} onChange={setAnnualRate} />
          {stepUpAvailable && withStepUp && <CalculatorSlider label="Annual contribution increase" value={stepUp} min={0} max={25}
            format={percent} onChange={setStepUp} />}
        </div>
      </div>
      <section className="sip-results" aria-label="Investment projection">
        {stepUpAvailable && <div className="sip-options sip-step-options" role="group" aria-label="Contribution step-up">
          <button type="button" aria-pressed={withStepUp} onClick={() => setWithStepUp(true)}>With step-up</button>
          <button type="button" aria-pressed={!withStepUp} onClick={() => setWithStepUp(false)}>Without step-up</button>
        </div>}
        <div aria-live="polite">
          {goalMode && <p className="sip-goal-result">Estimated starting contribution <strong>{currency(amount)} {unit}</strong></p>}
          <dl className="sip-breakdown">
            <div><dt>Total invested</dt><dd>{currency(invested)}</dd></div>
            <div><dt>Estimated growth</dt><dd>{currency(growth)}</dd></div>
            <div><dt>Projected value</dt><dd>{currency(total)}</dd></div>
          </dl>
        </div>
        <div className="sip-chart" aria-hidden="true">
          <div className="sip-chart-column"><div className="sip-chart-bar sip-chart-invested" style={{ height: `${invested / total * 100}%` }} /></div>
          <div className="sip-chart-column"><div className="sip-chart-bar sip-chart-total" /></div>
        </div>
        <div className="sip-chart-labels" aria-hidden="true"><span>Invested</span><span>Projected value</span></div>
        <p className="sip-note">Projection assumes a constant return and excludes fees and taxes. {daily ?
          "The model assumes 365 end-of-day contributions per year." : stepUpAvailable ?
          "Contributions are made at the end of each period. Step-up changes begin each new investment year." :
          "The one-time contribution is invested at the start of the term."}</p>
      </section>
    </div>
  </section>;
}
