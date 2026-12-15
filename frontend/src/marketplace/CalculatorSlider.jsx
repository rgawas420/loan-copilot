import { useState } from "react";
import "./calculatorSlider.css";

// The unit shown beside the typed box: "₹" for money, otherwise whatever follows the number in the formatted maximum
// ("%", "years", "points"). Fields whose format mixes units ("1 yr 6 mo") pass editableUnit themselves.
function unitFrom(format, max) {
  const text = format(max).trim();
  if (text.startsWith("₹")) return "₹";
  const suffix = text.replace(/^[-\d.,\s]+/, "").trim();
  return /\d/.test(suffix) ? "" : suffix;
}

export default function CalculatorSlider({ label, value, min, max, step = 1, format, onChange, editableUnit, children }) {
  const id = `hle-${label.toLowerCase().replaceAll(" ", "-")}`;
  const [draft, setDraft] = useState(null);
  const unit = editableUnit ?? unitFrom(format, max);
  const prefix = unit === "₹"; // the rupee sign goes before the number, other units after it
  const whole = Number.isInteger(step);
  return <div className="hle-field">
    <div className="hle-field-heading"><label htmlFor={id}>{label}</label>{children}<strong>{format(value)}</strong></div>
    <div className={prefix ? "ple-number ple-number-prefix" : "ple-number"}>
      {prefix && <span aria-hidden="true">{unit}</span>}
      <input type="number" inputMode={whole ? "numeric" : "decimal"} aria-label={unit ? `${label} (${unit})` : label}
        min={min} max={max} step="any" value={draft ?? value} onBlur={() => setDraft(null)} onChange={(event) => {
          const { value: typed, valueAsNumber, validity } = event.currentTarget;
          setDraft(typed);
          if (typed && validity.valid && !Number.isNaN(valueAsNumber)) onChange(whole ? Math.round(valueAsNumber) : valueAsNumber);
        }} />
      {!prefix && unit && <span aria-hidden="true">{unit}</span>}
    </div>
    <input id={id} type="range" min={min} max={max} step={step} value={value} aria-valuetext={format(value)}
      style={{ "--hle-fill": `${(value - min) * 100 / (max - min)}%` }}
      onChange={(event) => onChange(Number(event.target.value))} />
    <div className="hle-limits" aria-hidden="true"><span>{format(min)}</span><span>{format(max)}</span></div>
  </div>;
}
