import { useState } from 'react';
import { annuityFactor } from './calculators.js';

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

// presets: true (₹1L-15L) or a list of amounts in lakh; start: the starting { amount, rate, months } for a product.
export default function EmiCalculator({ presets = false, start = {} }) {
  const presetList = presets === true ? [1, 3, 5, 10, 15] : presets || [];
  const [amount, setAmount] = useState(() => {
    const preset = new URLSearchParams((typeof window === "undefined" ? "" : window.location.search)).get("amount");
    return /^[1-9][0-9]{0,8}$/.test(preset ?? "") ? preset : String(start.amount ?? 500000);
  });
  const [rate, setRate] = useState(String(start.rate ?? 10));
  const [months, setMonths] = useState(String(start.months ?? 36));
  const monthlyRate = Number(rate) / 1200;
  const valid = amount !== "" && rate !== "" && months !== "" &&
    Number(amount) > 0 && Number(amount) <= 1000000000 &&
    Number(rate) >= 0 && Number(rate) <= 50 &&
    Number.isInteger(Number(months)) && Number(months) >= 1 && Number(months) <= 480;
  const emi = Number(amount) / annuityFactor(monthlyRate, Number(months));
  return <section className="mp-calculator">
    <div className="mp-fields">
      {presetList.length > 0 && <div className="pl-presets" aria-label="Loan amount presets">
        {presetList.map((lakhs) => <button key={lakhs} type="button"
          aria-pressed={Number(amount) === lakhs * 100000} onClick={() => setAmount(String(lakhs * 100000))}>₹{lakhs >= 100 ? `${lakhs / 100}Cr` : `${lakhs}L`}</button>)}
      </div>}
      <label>Loan amount (₹)<input type="number" min="1" max="1000000000" value={amount} onChange={(event) => setAmount(event.target.value)} /></label>
      <label>Annual interest (%)<input type="number" min="0" max="50" step="any" value={rate} onChange={(event) => setRate(event.target.value)} /></label>
      <label>Repayment period (months)<input type="number" min="1" max="480" value={months} onChange={(event) => setMonths(event.target.value)} /></label>
    </div>
    <output aria-live="polite" data-invalid={!valid}>
      {valid ? <><span>Estimated monthly EMI</span><strong>{rupees.format(emi)}</strong><span>Total interest {rupees.format(emi * Number(months) - Number(amount))}</span><span>Total repayment {rupees.format(emi * Number(months))}</span></> : "Enter a positive amount up to ₹100 crore, interest between 0% and 50%, and 1–480 whole months."}
    </output>
  </section>;
}
