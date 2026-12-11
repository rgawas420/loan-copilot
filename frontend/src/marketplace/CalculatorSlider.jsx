export default function CalculatorSlider({ label, value, min, max, step = 1, format, onChange, children }) {
  const id = `hle-${label.toLowerCase().replaceAll(" ", "-")}`;
  return <div className="hle-field">
    <div className="hle-field-heading"><label htmlFor={id}>{label}</label>{children}<strong>{format(value)}</strong></div>
    <input id={id} type="range" min={min} max={max} step={step} value={value} aria-valuetext={format(value)}
      style={{ "--hle-fill": `${(value - min) * 100 / (max - min)}%` }}
      onChange={(event) => onChange(Number(event.target.value))} />
    <div className="hle-limits" aria-hidden="true"><span>{format(min)}</span><span>{format(max)}</span></div>
  </div>;
}
