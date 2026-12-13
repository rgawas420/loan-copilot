import { useState } from "react";
import { estimateGst } from "./calculators.js";
import gstArt from "./gst-calculator-art.webp";
import "./gstCalculator.css";
import { H1, Intro } from "./seoContent.jsx";

const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const ratePresets = [0, 3, 5, 12, 18, 28];

export default function GstCalculator() {
  const [inclusive, setInclusive] = useState(false);
  const [amount, setAmount] = useState("");
  const [rate, setRate] = useState("5");
  const [customRate, setCustomRate] = useState("");
  const [result, setResult] = useState(null);

  function calculate(event) {
    event.preventDefault();
    setResult(estimateGst({ amount: Number(amount), rate: Number(rate === "custom" ? customRate : rate), inclusive }));
  }

  return <section className="mp-wrap gst-page">
    <div className="gst-layout">
      <div>
        <H1>GST Calculator</H1>
        <Intro>Add GST to a price or work backwards from a total to find the amount before tax.</Intro>
        <form className="gst-form" onSubmit={calculate} onChange={() => setResult(null)}>
          <fieldset className="gst-mode">
            <legend>Does the amount include GST?</legend>
            <label><input type="radio" name="gst-mode" checked={!inclusive} onChange={() => setInclusive(false)} /> GST exclusive</label>
            <label><input type="radio" name="gst-mode" checked={inclusive} onChange={() => setInclusive(true)} /> GST inclusive</label>
          </fieldset>
          <label>{inclusive ? "Amount including GST (₹)" : "Amount before GST (₹)"}
            <input type="number" min="0" max="1000000000" step="0.01" required
              value={amount} placeholder="Enter amount" onChange={(event) => setAmount(event.target.value)} />
          </label>
          <label>GST rate
            <select value={rate} onChange={(event) => setRate(event.target.value)}>
              {ratePresets.map((value) => <option key={value} value={value}>{value}%</option>)}
              <option value="custom">Other rate</option>
            </select>
          </label>
          {rate === "custom" && <label>Custom GST rate (%)
            <input type="number" min="0" max="100" step="any" required value={customRate}
              onChange={(event) => setCustomRate(event.target.value)} />
          </label>}
          <button className="gst-submit" type="submit">Calculate GST</button>
        </form>
      </div>
      <div className="gst-visual">
        <img src={gstArt} alt="" decoding="async" />
        <div aria-live="polite">
          {result && <section className="gst-results" aria-labelledby="gst-results-title">
            <h2 id="gst-results-title">GST breakdown</h2>
            <dl>
              <div><dt>Amount before GST</dt><dd>{money.format(result.base)}</dd></div>
              <div><dt>GST amount</dt><dd>{money.format(result.tax)}</dd></div>
              <div><dt>Amount including GST</dt><dd>{money.format(result.total)}</dd></div>
            </dl>
          </section>}
        </div>
      </div>
    </div>
  </section>;
}
