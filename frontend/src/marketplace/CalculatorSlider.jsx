import { useState } from "react";
import "./calculatorSlider.css";

export default function CalculatorSlider({ label, value, min, max, step = 1, format, onChange, editableUnit, children }) {
  const id = `hle-${label.toLowerCase().replaceAll(" ", "-")}`;
  const [draft, setDraft] = useState(null);
  return <div className="hle-field">
    <div className="hle-field-heading"><label htmlFor={id}>{label}</label>{children}<strong>{format(value)}</strong></div>
    {editableUnit && <div className="ple-number">
      <input type="number" aria-label={`${label} (${editableUnit})`} min={min} max={max} step={step}
        value={draft ?? value} onBlur={() => setDraft(null)} onChange={(event) => {
          const { value: typed, valueAsNumber, validity } = event.currentTarget;
          setDraft(typed);
          if (typed && validity.valid) onChange(valueAsNumber);
        }} />
      <span aria-hidden="true">{editableUnit}</span>
    </div>}
    <input id={id} type="range" min={min} max={max} step={step} value={value} aria-valuetext={format(value)}
      style={{ "--hle-fill": `${(value - min) * 100 / (max - min)}%` }}
      onChange={(event) => onChange(Number(event.target.value))} />
    <div className="hle-limits" aria-hidden="true"><span>{format(min)}</span><span>{format(max)}</span></div>
  </div>;
}
