import { useRef, useState } from "react";
import EmiCalculator from "./EmiCalculator.jsx";
import { annuityFactor } from "./calculators.js";
import { productPages } from "./productPages.js";
import { TabArrows, useSectionTabs } from "./sectionTabs.jsx";
import personalHero from "./personal-loan-hero.webp";
import "./personalLoan.css";

// One main loan page (Personal, Business, Home, Loan Against Property). The layout is shared; every word, number
// and sample offer comes from productPages.js, so each page has its own content.

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const heroImages = { personal: personalHero };
const sectionLinks = [
  ["pl-emi", "EMI calculator"], ["pl-offers", "Compare offers"], ["pl-rates", "Rates and charges"],
  ["pl-eligibility", "Eligibility"], ["pl-faq", "FAQs"],
];
const filterSets = {
  days: { label: "Processing time", options: [["all", "Any time"], ["1", "Up to 1 day"], ["3", "Up to 3 days"]] },
  fee: { label: "Processing fee", options: [["all", "Any fee"], ["0", "No fee"], ["1", "Up to 1%"]] },
};

const emiOf = (amount, rate, months) => amount / annuityFactor(rate / 1200, months);
const lakhs = (value) => value >= 100 ? `₹${value / 100} crore` : `₹${value} lakh`;
function shown(value, unit) {
  if (unit === "%") return `${value}%`;
  if (unit === "lakh") return lakhs(value);
  if (unit === "days") return `${value} ${value === 1 ? "day" : "days"}`;
  if (unit === "years") return `${value} years`;
  return `${value}${unit.startsWith("%") ? "" : " "}${unit}`;
}

function OfferList({ name, offers }) {
  const sortKey = offers.fields.some(([key]) => key === "max") ? "max" : "ltv";
  const sortLabel = sortKey === "max" ? "Highest loan amount" : "Highest share of property value";
  const filters = [...offers.filters.map((key) => ({ key, ...filterSets[key] })),
    { key: "sort", label: "Sort by", options: [["default", "Default"], ["rate", "Lowest interest rate"], ["size", sortLabel]] }];
  const defaults = Object.fromEntries(filters.map(({ key }) => [key, key === "sort" ? "default" : "all"]));
  const [selection, setSelection] = useState(defaults);
  const [expanded, setExpanded] = useState(false);
  const list = offers.list.filter((offer) => offers.filters.every((key) =>
    selection[key] === "all" || offer[key] <= Number(selection[key])));
  if (selection.sort === "rate") list.sort((a, b) => a.rate - b.rate);
  if (selection.sort === "size") list.sort((a, b) => b[sortKey] - a[sortKey]);

  return <section id="pl-offers" className="pl-section">
    <h2>Compare {name.toLowerCase()} examples</h2>
    <p>Illustrative offers for comparing costs. Figures are sample data and do not represent live lender quotes.</p>
    <div className="pl-comparison">
      <aside className="pl-filters" aria-label="Filter sample offers">
        <div className="pl-filter-title"><h3>Filters</h3>
          <button type="button" onClick={() => { setSelection(defaults); setExpanded(false); }}>Clear all</button>
        </div>
        {filters.map(({ key, label, options }) => <fieldset key={key}>
          <legend>{label}</legend>
          {options.map(([value, text]) => <label key={value}>
            <input type="radio" name={key} value={value} checked={selection[key] === value}
              onChange={() => setSelection((previous) => ({ ...previous, [key]: value }))} />{text}
          </label>)}
        </fieldset>)}
      </aside>
      <div>
        <p className="pl-results-count" role="status">{list.length} sample {list.length === 1 ? "offer" : "offers"}</p>
        <div className="pl-offer-list">
          {list.slice(0, expanded ? list.length : 6).map((offer) => <article className="pl-offer" key={offer.id}>
            <h3><span aria-hidden="true">{offer.id}</span>Sample offer {offer.id}</h3>
            <dl>{offers.fields.map(([key, label, unit]) => <div key={key}><dt>{label}</dt><dd>{shown(offer[key], unit)}</dd></div>)}</dl>
            <a href="#pl-next">Application guidance <span aria-hidden="true">→</span></a>
          </article>)}
        </div>
        {list.length === 0 && <p>Try widening the filters to see more examples.</p>}
        {list.length > 6 && <button className="pl-outline" type="button" onClick={() => setExpanded(!expanded)}>
          {expanded ? "Show fewer offers" : "Show more offers"}
        </button>}
      </div>
    </div>
  </section>;
}

function HeroExample({ example }) {
  const emi = emiOf(example.amount, example.rate, example.months);
  const years = example.months / 12;
  return <div className="pl-hero-example" aria-label="Example EMI">
    <span className="pl-hero-example-label">Example</span>
    <p>{example.label} at {example.rate}% for {years} {years === 1 ? "year" : "years"}</p>
    <strong>{rupees.format(emi)}<small> a month</small></strong>
    <dl>
      <div><dt>Total interest</dt><dd>{rupees.format(emi * example.months - example.amount)}</dd></div>
      <div><dt>Total repayment</dt><dd>{rupees.format(emi * example.months)}</dd></div>
    </dl>
    <p className="pl-hero-example-note">Illustration only, excluding fees. Try your own figures below.</p>
  </div>;
}

export default function LoanProductPage({ slug, accountHref }) {
  const page = productPages[slug];
  const { name, hero, calculator, how, rates, eligibility } = page;
  const example = rates.example;
  const tabs = useRef(null);
  // phones only: the bottom bar can be folded down to its handle for the rest of the session
  const [barFolded, setBarFolded] = useState(() => {
    try { return sessionStorage.getItem("mp-bottom-bar") === "folded"; } catch { return false; }
  });
  const foldBar = () => {
    setBarFolded(!barFolded);
    try { sessionStorage.setItem("mp-bottom-bar", barFolded ? "open" : "folded"); } catch { /* storage blocked: fold for this page only */ }
  };
  useSectionTabs(tabs);
  return <div className="pl">
    <section className="pl-hero">
      <div className="mp-wrap pl-hero-grid">
        <div className="pl-hero-copy">
          <h1>{hero.title}</h1>
          <p>{hero.copy}</p>
          <ul aria-label={`${name} resources`}>
            {hero.chips.map(([icon, label]) => <li key={label}><span aria-hidden="true">{icon}</span>{label}</li>)}
          </ul>
          <a className="mp-button" href="#pl-offers">Compare loan examples <span aria-hidden="true">→</span></a>
        </div>
        {hero.image ? <div className="pl-hero-art"><img src={heroImages[hero.image]} alt="" fetchPriority="high" /></div>
          : <div className="pl-hero-side"><HeroExample example={hero.example} /></div>}
      </div>
    </section>
    <nav className="pl-jump" aria-label="On this page" ref={tabs}>
      <div className="mp-wrap" data-tabs>{sectionLinks.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}</div>
      <TabArrows />
    </nav>
    <div className="mp-wrap pl-body">
      <nav className="pl-breadcrumb" aria-label="Breadcrumb"><a href="/">Home</a><span> / {name.replace(/\b\w/g, (c) => c.toUpperCase())}</span></nav>
      <section id="pl-emi" className="pl-section pl-emi">
        <h2>Calculate your {name.toLowerCase()} EMI</h2>
        <EmiCalculator presets={calculator.presets} start={calculator.start} />
        {calculator.extra && <p><a href={calculator.extra[0]}>{calculator.extra[1]} <span aria-hidden="true">→</span></a></p>}
      </section>
      <OfferList name={name} offers={page.offers} />
      <div className="pl-guide-layout">
        <div>
          <section className="pl-section">
            <h2>{how.title}</h2>
            <p>{how.copy}</p>
            <h3>{how.stepsTitle}</h3>
            <ol>{how.steps.map((step) => <li key={step}>{step}</li>)}</ol>
          </section>
          <section id="pl-rates" className="pl-section">
            <h2>Interest rates and charges</h2>
            <p>{rates.copy}</p>
            <table><thead><tr><th scope="col">Cost</th><th scope="col">What to check</th></tr></thead>
              <tbody>{rates.rows.map(([cost, check]) => <tr key={cost}><th scope="row">{cost}</th><td>{check}</td></tr>)}</tbody>
            </table>
            <h3>Example EMI on a {example.label} loan</h3>
            <p>Illustration at {example.rate}% annual interest, excluding fees.</p>
            <table><thead><tr><th scope="col">Tenure</th><th scope="col">Monthly EMI</th><th scope="col">Total interest</th></tr></thead>
              <tbody>{example.tenures.map((months) => {
                const emi = emiOf(example.amount, example.rate, months);
                return <tr key={months}><th scope="row">{example.unit === "years" ? `${months / 12} years` : `${months} months`}</th>
                  <td>{rupees.format(emi)}</td><td>{rupees.format(emi * months - example.amount)}</td></tr>;
              })}</tbody>
            </table>
          </section>
          <section id="pl-eligibility" className="pl-section">
            <h2>{name} eligibility and documents</h2>
            <p>{eligibility.copy}</p>
            <h3>Documents you may need</h3>
            <ul>{eligibility.documents.map((document) => <li key={document}>{document}</li>)}</ul>
            <h3>{eligibility.listTitle}</h3>
            <ul>{eligibility.list.map((item) => <li key={item}>{item}</li>)}</ul>
          </section>
        </div>
        <aside id="pl-next" className="pl-next">
          <h2>Prepare your next step</h2>
          <p>Use Loan Copilot to work through your borrowing questions and prepare your documents.</p>
          <a className="mp-button" href={accountHref}>Continue to Loan Copilot <span aria-hidden="true">→</span></a>
        </aside>
      </div>
      <section id="pl-faq" className="pl-faq pl-section">
        <h2>{name} FAQs</h2>
        {page.faq.map(([question, answer]) => <details key={question}><summary>{question}</summary><p>{answer}</p></details>)}
      </section>
      <section className="pl-section">
        <h2>{name} guides and tools</h2>
        <div className="pl-guides">{page.guides.map(([title, copy, href, icon]) => <a key={href} href={href}>
          <span aria-hidden="true">{icon}</span><h3>{title}</h3><p>{copy}</p>
        </a>)}</div>
      </section>
    </div>
    <div className="pl-bottom" data-folded={barFolded ? "" : undefined}>
      <button type="button" className="pl-bottom-handle" aria-expanded={!barFolded} aria-controls="pl-bottom-content"
        aria-label={barFolded ? "Show the EMI shortcut" : "Hide the EMI shortcut"} onClick={foldBar}><span aria-hidden="true" /></button>
      <div className="mp-wrap" id="pl-bottom-content"><span>{page.bottom[0]}</span><a href="#pl-emi">{page.bottom[1]} <span aria-hidden="true">→</span></a></div>
    </div>
  </div>;
}
