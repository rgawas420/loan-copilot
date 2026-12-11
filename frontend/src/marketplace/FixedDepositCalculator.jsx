import { useState } from "react";
import CalculatorSlider from "./CalculatorSlider.jsx";
import { estimateFixedDeposit } from "./calculators.js";
import "./fixedDeposit.css";

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const money = (value) => rupees.format(value);
const percent = (value) => `${value}%`;
const seniorBonus = 0.5;

export default function FixedDepositCalculator() {
  const [amount, setAmount] = useState(100000);
  const [rate, setRate] = useState(8);
  const [months, setMonths] = useState(60);
  const [years, setYears] = useState(true);
  const [senior, setSenior] = useState(false);
  const [payout, setPayout] = useState("cumulative");
  const effectiveRate = rate + (senior ? seniorBonus : 0);
  const result = estimateFixedDeposit({ amount, annualRate: effectiveRate, months, payout });
  const principalShare = `${amount / result.total * 100}%`;
  const period = (value) => {
    if (!years) return `${value} months`;
    const wholeYears = Math.floor(value / 12);
    return value % 12 ? `${wholeYears} yr ${value % 12} mo` : `${wholeYears} years`;
  };

  return <section className="mp-wrap fd-page">
    <h1>Fixed Deposit Calculator</h1>
    <div className="fd-layout">
      <section className="fd-controls" aria-labelledby="fd-controls-heading">
        <h2 id="fd-controls-heading">Calculate your fixed deposit</h2>
        <div className="fd-field-card">
          <CalculatorSlider label="Deposit amount" value={amount} min={50000} max={5000000} step={10000} format={money} onChange={setAmount} />
          <div className="fd-options" role="group" aria-label="Deposit amount presets">
            {[1, 5, 10, 15, 20].map((lakhs) => <button key={lakhs} type="button" aria-pressed={amount === lakhs * 100000}
              onClick={() => setAmount(lakhs * 100000)}>₹{lakhs}L</button>)}
          </div>
        </div>
        <div className="fd-fields">
          <div className="fd-field-card">
            <CalculatorSlider label="Base annual interest rate" value={rate} min={4} max={20} step={0.05} format={percent} onChange={setRate} />
          </div>
          <div className="fd-field-card">
            <CalculatorSlider label="Deposit tenure" value={months} min={12} max={120} format={period} onChange={setMonths} />
            <div className="fd-options" role="group" aria-label="Tenure display units">
              <button type="button" aria-pressed={!years} onClick={() => setYears(false)}>Months</button>
              <button type="button" aria-pressed={years} onClick={() => setYears(true)}>Years</button>
            </div>
          </div>
        </div>
        <div className="fd-settings">
          <label>Interest payout<select value={payout} onChange={(event) => setPayout(event.target.value)}>
            <option value="cumulative">At maturity</option>
            <option value="monthly">Monthly payout</option>
            <option value="quarterly">Quarterly payout</option>
          </select></label>
          <fieldset className="fd-options">
            <legend>Model a senior citizen rate</legend>
            <button type="button" aria-pressed={senior} onClick={() => setSenior(true)}>Yes</button>
            <button type="button" aria-pressed={!senior} onClick={() => setSenior(false)}>No</button>
          </fieldset>
        </div>
        <p className="fd-note">The senior citizen scenario adds an illustrative {seniorBonus} percentage points to the base rate. Actual rates vary by provider.</p>
      </section>
      <section className="fd-summary" aria-labelledby="fd-summary-heading">
        <div className="fd-result" aria-live="polite">
          <div>
            <h2 id="fd-summary-heading">{payout === "cumulative" ? "Estimated maturity amount" : "Estimated total received"}</h2>
            <strong className="fd-total">{money(result.total)}</strong>
            <dl>
              <div><dt>Deposit amount</dt><dd>{money(amount)}</dd></div>
              <div><dt>Interest earned</dt><dd>{money(result.interest)}</dd></div>
              <div><dt>Rate used</dt><dd>{percent(effectiveRate)}</dd></div>
              {payout !== "cumulative" && <>
                <div><dt>{payout === "monthly" ? "Monthly payout" : "Quarterly payout"}</dt><dd>{money(result.regularPayout)}</dd></div>
                <div><dt>Principal returned at maturity</dt><dd>{money(result.maturity)}</dd></div>
              </>}
            </dl>
          </div>
          <div className="fd-chart" aria-hidden="true" style={{ "--fd-principal-share": principalShare }}>
            <div className="fd-chart-deposit" /><div className="fd-chart-total" />
          </div>
        </div>
        <h3>Compare example rates</h3>
        <p className="fd-note">Illustrative scenarios. These rates are not bank offers.</p>
        <div className="fd-scenarios">
          {[7, 8, 9].map((exampleRate) => <button key={exampleRate} type="button" aria-pressed={rate === exampleRate}
            onClick={() => setRate(exampleRate)}><strong>{percent(exampleRate)}</strong><span>Use base rate</span></button>)}
        </div>
        <p className="fd-note">{payout === "cumulative" ? "Assumes quarterly compounding." : "Assumes simple interest paid out, with no reinvestment. A partial payout period is prorated in the total."} Estimates exclude taxes and fees.</p>
      </section>
    </div>
  </section>;
}
